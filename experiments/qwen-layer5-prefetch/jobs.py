"""Run the preregistered screen and full-layer confirmations in one isolated service."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from validate_case import validate

ROOT=Path(__file__).resolve().parent
GIB=1024**3
POLICIES={'off':('none',1),'next1':('next_page',1),'role1':('pc_role_stride',1),'role4':('pc_role_stride',4),
          'atp':('atp',1),'sbfp':('sbfp',1),'walk1':('walk_delta',1),'walk4':('walk_delta',4),'walk4_guard':('walk_delta_guard',4)}
SLOTS=(4,16,1088)
WINDOWS=('q7_early','q7_mid','s17_early','s17_mid')


def read(p): return json.loads(p.read_bytes())


def digest(obj): return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def save(p,obj):
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,sort_keys=True,indent=1,allow_nan=False)+'\n'); tmp.replace(p)


def snapshot():
    cg=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')
    available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
    memory=int((cg/'memory.current').read_text()); ram=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file())
    if available<32*GIB or memory+ram>=8*GIB or ram>=GIB//2: raise RuntimeError(f'memory guard: {available}, {memory}, {ram}')
    assert (cg/'memory.swap.max').read_text().strip()=='0' and int((cg/'memory.swap.current').read_text())==0
    return available,memory,ram


def collect_row(stats,metrics):
    m=stats['measurement']; pf=m['prefetch']; mmu=m['mmu']; owners=m['translation_accounting']['by_owner']
    lead=lambda name:{k:pf[name][k] for k in ('avg','p50','p95','count')}
    return dict(cycles=m['cycles'],retired=m['retired'],pim=m['pim_instructions'],pim_requests=metrics['pim_translation_requests'],
                layout=metrics['layout_sha256'],pim_walks=metrics['independent_pim_walks'],pf_walks=owners['prefetch']['completed_walks'],
                all_walks=sum(x['completed_walks'] for x in owners.values()),total_pte_dram=sum(x['pte_transactions']['dram'] for x in owners.values()),
                l1_full=mmu['l1_mshr_full_cycles'],stlb_full=mmu['stlb_mshr_full_cycles'],translation_cycles=m['cycle_partition']['translation'],
                issued=pf['issued'],outcomes=pf['outcomes'],events=pf['event_counters'],consumers=pf['useful_by_consumer'],
                queue_wait=lead('candidate_queue_wait_cycles'),timely_lead=lead('timely_lead_cycles'),late_remaining=lead('late_remaining_cycles'),
                warmup_first_use=pf['warmup_trigger_first_used_during_measurement'])


def run_case(manifest,window,slots,label,binary='experiment',gate='',overrides=None,area='runs',tlb_entries=None,
             producer_cpu=2,simulator_cpu=6):
    ident='-'.join(filter(None,[gate,window,str(slots),label])); dst=ROOT/area/ident
    # A finished case can be re-used after an SSH interruption. A partial case
    # requires manual examination and is never overwritten.
    if (dst/'receipt.json').exists():
        row=read(dst/'receipt.json'); assert row['status']=='passed' and row['id']==ident
        assert hashlib.sha256((dst/'output.json').read_bytes()).hexdigest()==row['output_sha256']; return row
    dst.mkdir(parents=True,exist_ok=False); start=time.monotonic(); print('START',ident,flush=True)
    spec=manifest['cases'][window]; model=spec['model']; ctrl=manifest['controls'][model]
    config=read(ROOT/(model+'-config.json')); prefetch=config['translation_prefetch']
    policy,distance=POLICIES[label]; prefetch.update(policy=policy,distance=distance)
    if overrides: prefetch.update(overrides)
    assert prefetch['scope']=='pim' and prefetch['suppress_known_pim_pages'] and prefetch['outstanding']==4 and prefetch['queue']==64 and prefetch['issue_ports']==1
    save(dst/'config.json',config)
    raw=(ROOT/'source-mmu.cfg').read_text();assert raw.splitlines().count('l1_mshrs 4')==1
    mmu_config=raw.replace('l1_mshrs 4\n',f'l1_mshrs {slots}\n')
    if tlb_entries is not None:
        for level,entries,original,ways in zip(('l1','stlb'),tlb_entries,(64,1536),(4,6),strict=True):
            assert entries>0 and entries%ways==0
            key=f'{level}_entries {original}\n'
            assert mmu_config.count(key)==1
            mmu_config=mmu_config.replace(key,f'{level}_entries {entries}\n')
    (dst/'mmu.cfg').write_text(mmu_config)
    trace=ROOT/spec['file'];assert trace.stat().st_size==spec['bytes']; destination=dst/'output.json'
    fd=os.memfd_create('pim-prefetch-replay');os.fchmod(fd,0o700)
    with (ROOT/binary).open('rb') as src,os.fdopen(os.dup(fd),'wb') as dest:shutil.copyfileobj(src,dest)
    env=dict(os.environ,PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',PREF_ROI=str(spec['warmup']))
    producer=None;sim=None;minimum=2**63;peak=0;peak_ram=0
    try:
        snapshot()
        with (dst/'sim.log').open('wb') as log,(dst/'audit.log').open('wb') as diag,(dst/'gzip.log').open('wb') as gz:
            producer=subprocess.Popen(['taskset','-c',str(producer_cpu),'gzip','-dc',str(trace)],stdout=subprocess.PIPE,stderr=gz)
            sim=subprocess.Popen(['taskset','-c',str(simulator_cpu),f'/proc/self/fd/{fd}',str(dst/'config.json'),str(dst/'mmu.cfg'),'-',str(destination)],
                                 stdin=producer.stdout,stdout=log,stderr=diag,env=env,pass_fds=(fd,))
            producer.stdout.close()
            while sim.poll() is None or producer.poll() is None:
                assert sim.poll() in (None,0) and producer.poll() in (None,0),'child failed'
                av,used,ram=snapshot();minimum=min(av,minimum);peak=max(used,peak);peak_ram=max(ram,peak_ram)
                if time.monotonic()-start>1800 or (dst/'sim.log').stat().st_size>4*1024**2: raise RuntimeError('case limit')
                time.sleep(1 if window=='q7_full' else .35)
        assert sim.returncode==producer.returncode==0
        out=read(destination); s=out['summary']; m=s['measurement']; warm=spec['warmup']; n=spec['count']
        job=dict(unit=window,begin=warm,end=warm+n,warmup_begin=0,expected_pim=spec['expected_pim'])
        metrics=validate(out,dict(model=model,page_count=ctrl['pages']),job,policy)
        assert metrics['layout_sha256']==ctrl['layout'] and m['prefetch']['policy']==policy
        if slots==1088: assert m['mmu']['l1_mshr_full_cycles']==0
        if window=='q7_full' and label=='off' and tlb_entries in (None,(64,1536)):
            expected=manifest['controls']['full_off'][str(slots)]
            assert digest(m)==expected['measurement_sha256'] and s['cycles']==expected['whole'],'full control mismatch'
        row=collect_row(s,metrics); row.update(id=ident,status='passed',window=window,slots=slots,policy=label,binary=binary,
            output_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),measurement_sha256=digest(m),wall_seconds=round(time.monotonic()-start,2),
            min_available=minimum,peak_service_memory=peak,peak_ram=peak_ram)
        if label.startswith('walk'):
            lines=[line for line in (dst/'audit.log').read_text().splitlines() if line.startswith('WALK_AUDIT ')]
            assert len(lines)==1 or (not lines and row['pim_walks']==0)
            keys=['triggers','untrained','bad','raw','throttled','admitted','evaluated','correct']
            values=list(map(int,lines[0].split()[1:])) if lines else [0]*8
            audit=dict(zip(keys,values,strict=True)); assert audit['triggers']==audit['untrained']+audit['bad']+audit['raw']
            assert audit['correct']<=audit['evaluated']<=audit['raw'] and audit['admitted']<=audit['raw']-audit['throttled']
            row['walk_audit']=audit
        if ident=='q7_early-4-walk1' and (ROOT/'failures/mixed-log/output.json').exists():
            assert row['output_sha256']==hashlib.sha256((ROOT/'failures/mixed-log/output.json').read_bytes()).hexdigest()
        save(dst/'receipt.json',row)
        print('PASS',ident,row['cycles'],flush=True)
        print('ROW '+json.dumps(row,separators=(',',':')),flush=True)
        return row
    except BaseException as exc:
        save(dst/'failure.json',dict(id=ident,error=repr(exc)));raise
    finally:
        for child in (sim,producer):
            if child is not None and child.poll() is None: child.terminate();child.wait(timeout=5)
        os.close(fd)


def main():
    m=read(ROOT/'manifest.json'); assert hashlib.sha256((ROOT/'source-mmu.cfg').read_bytes()).hexdigest()=='2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2'
    for spec in m['cases'].values():
        if 'sha256' in spec: assert hashlib.sha256((ROOT/spec['file']).read_bytes()).hexdigest()==spec['sha256']
    for model in ('qwen7b','smollm17'): assert hashlib.sha256((ROOT/(model+'-config.json')).read_bytes()).hexdigest()==m['controls'][model]['config_sha256']
    stock=run_case(m,'q7_early',4,'role1','stock','reference');test=run_case(m,'q7_early',4,'role1')
    assert stock['measurement_sha256']==test['measurement_sha256']
    run_case(m,'q7_full',4,'off')
    rows={}
    for window in WINDOWS:
        for slots in SLOTS:
            for label in POLICIES: rows[window,slots,label]=run_case(m,window,slots,label)
    score={label:sum(1-rows[w,s,label]['cycles']/rows[w,s,'off']['cycles'] for w in WINDOWS[:2] for s in SLOTS)/6 for label in list(POLICIES)[1:]}
    winner=max(score,key=score.get); finalists=list(dict.fromkeys(['walk4',winner]));save(ROOT/'selection.json',dict(scores=score,winner=winner,finalists=finalists))
    for label in finalists:
        for slots in SLOTS: run_case(m,'q7_full',slots,label)
    save(ROOT/'complete.json',dict(short_cases=len(rows),finalists=finalists,stock_control_exact=True,full_control_exact=True))


if __name__=='__main__': main()
