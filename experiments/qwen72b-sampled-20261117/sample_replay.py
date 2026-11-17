"""Time seven native 72B windows against their same-input, same-geometry Oracle."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import traceback

from server_capture import ATTEMPT, DATA, ROOT, SHAPES, PIM_PER_TOKEN, GIB, available, limits, load, need, now, save, sha
from build_timing import BIN, CFG, COMBO, GATE, PIPE

PACKAGE=Path('/tmp/pim-qwen32b-full64-20261117/package')
OLD=Path('/tmp/pim-four-compute-strata-20261116-v1')
sys.path[:0]=[str(PACKAGE/'experiments'/name) for name in
             ('pim-four-compute-full64-20261116','champsim-tlb-oracles-20261116','stage541-layer-sampling','qwen32b-capture')]
sys.path.append(str(OLD))
sys.path.insert(0,str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent.parent/'champsim-ptw-capacity-20261117'))
from ptw_capacity import CASES as PTW_CASES, CAPACITIES, CONTROL, metrics as ptw_metrics, write_config
from full_decode import vm_inventory
from policy import build_plan
from ram_workspace import HostMemoryReserveReached, monitored
from send import candidates
from strata_campaign import inspect_case
from stream_native import Normalizer, make_header
from timing_input import check_stream_identity, check_workload

TRACE=ROOT/'trace-mount/selected.jsonl.zst'
UNIT='pim-qwen72b-sampled-timing-20261117'+ATTEMPT
WINS=('layer-001','layer-014','layer-040','layer-066','layer-080','entry','head_tail')
CASES=('baseline',CONTROL,'walkers-queue-pte','walkers','walkers-queue')
OUT=ROOT/'timing'


def active(name):
    return subprocess.run(['systemctl','--user','is-active','--quiet',name+'.service']).returncode==0


def systemd(name,core,*args):
    subprocess.run(['systemd-run','--user','--unit='+name,'-p','WorkingDirectory='+str(ROOT),
        '-p','UMask=0077','-p','Nice=10','-p','CPUQuota=100%','-p','MemoryMax='+str(20*GIB),
        '-p','MemorySwapMax=0','-p','LimitAS='+str(128*GIB),'-p','LimitCORE=0',
        '/usr/bin/taskset','-c',str(core),'/usr/bin/python3','-B',str(ROOT/'sample_replay.py'),*args],check=True)


def describe():
    capture=load(DATA/'capture.json')
    need(capture['status']=='capture_complete' and TRACE.stat().st_size==capture['archive']['bytes'],'unaccepted 72B trace')
    for name,digest in capture['metadata_sha256'].items(): need(sha(DATA/name)==digest,'changed metadata '+name)
    markers=[json.loads(line) for line in (DATA/'markers.jsonl').read_bytes().splitlines()]
    check_stream_identity(markers)
    contract=load(PACKAGE/'reports/qwen32b-capture-20261102/input-contract.json')
    check_workload(load(DATA/'workload.json'),load(DATA/'routing.json'),contract,traced=True)
    plan=build_plan(markers,80,'Qwen2.5-72B-Instruct')
    grouped={u['name']:u for u in plan['units']}
    need(set(grouped)==set(WINS) and plan['full']['expected_pim']==PIM_PER_TOKEN,'unexpected sample plan')
    calls=[row for row in markers if row['event']=='PIM_GEMV_BEGIN']
    ends={row['invocation_id']:row['seq'] for row in markers if row['event']=='PIM_GEMV_END'}
    need([(row['m'],row['k']) for row in calls]==list(SHAPES)*2 and len(ends)==len(calls),'wrong projection list')
    for r in calls:
        need(r['seq']<ends[r['invocation_id']] and r['ldm_elements']==r['m'] and r['accumulator_pairs']==4
             and r['result_dtype']=='fp32' and r['beta']==0,'nonmatching native GEMV')
    inv=load(DATA/'inventory.json')
    vm=vm_inventory(inv,calls)
    return capture,plan,grouped,inv,vm


def job_for(group):
    return dict(name=group['name']+'-warm1',unit=group['name'],begin=group['begin'],end=group['end'],
                warmup_begin=group['warmup_begins']['1'],expected_pim=group['expected_pim'],warmup_layers=1)


def encoded(value):
    return json.dumps(value,separators=(',',':')).encode()+b'\n'


def feed(group,folder):
    with (folder/'input.fifo').open('wb',buffering=1<<20) as out:
        cap,plan,groups,inv,vm=describe()
        job=job_for(groups[group]);start,begin,end=(job[k] for k in ('warmup_begin','begin','end'))
        regs={str(r):i+1 for i,r in enumerate(sorted(inv['registers']))}
        pages=[[1,p*4096] for a,b in inv['code_page_ranges'] for p in range(a,b)]
        header=make_header(dict(plan=plan,remap=regs,source='72b/selected.jsonl.zst',
               vm_sha256=hashlib.sha256(json.dumps(vm,sort_keys=True,separators=(',',':')).encode()).hexdigest()),job)
        header['instruction_pages']=pages
        digest=hashlib.sha256()
        def emit(block):
            out.write(block);digest.update(block)
        emit(encoded(header));emit(encoded(vm));out.flush()
        norm=Normalizer(regs)
        counts=dict(warm_pim=0,warm_cpu=0,measured_pim=0,measured_cpu=0,lookahead=0)
        pos=start
        proc=subprocess.Popen(['zstd','-q','--long=25','-dc','--',str(TRACE)],stdout=subprocess.PIPE,bufsize=1<<20)
        try:
            buf=bytearray()
            for seq,raw in candidates(proc.stdout,start,end):
                need(seq==pos,'missing or duplicated native instruction')
                buf.extend(norm.line(raw,seq,start));pos+=1
                if seq==end: counts['lookahead']+=1
                else:
                    if b'"event":"PIM_OP"' in raw: kind='pim'
                    else:
                        need(b'"event":"CPU_INSTR"' in raw,'unexpected instruction type')
                        kind='cpu'
                    counts[('warm_' if seq<begin else 'measured_')+kind]+=1
                if len(buf)>=1<<20:
                    emit(buf);buf.clear()
            if buf:emit(buf)
            if end==plan['source_total']:need(proc.wait()==0,'unexpected compressed EOF')
        finally:
            proc.stdout.close()
            if proc.poll() is None:proc.terminate();proc.wait()
        need(pos-start==end-start+int(end<plan['source_total']) and
             counts['measured_cpu']+counts['measured_pim']==end-begin and
             counts['measured_pim']==job['expected_pim'],'incorrect window length or tile count')
        out.flush()
    save(folder/'input.json',dict(job=job,sha256=digest.hexdigest(),archive_sha256=cap['archive']['sha256'],counts=counts,
         inventory=[sum(x['length']//4096 for x in vm['segments']),len(pages)]))


def check_case(folder,case,job,base=None,combo=None):
    inp=load(folder/'input.json')
    need(inp['job']==job,'timed wrong window')
    l1,stlb=(8,16) if case=='baseline' else (1088,1088)
    walkers,queue,_=CAPACITIES[case if case in PTW_CASES else CONTROL]
    metrics=inspect_case(folder,job,None,l1_mshrs=l1,stlb_mshrs=stlb,inventory_counts=tuple(inp['inventory']),
                         walkers=walkers,pending_queue=queue)
    summary=load(folder/'output.json')['summary']
    need(summary['physical_layout']['dram_bytes']==256*GIB and not summary.get('pim_perfect_l1_counterfactual')
         and not summary.get('all_demand_l1_hit') and not summary['ideal_translation_oracle']
         and not summary['perfect_l1_counterfactual'],'geometry or oracle scope differs')
    for window in (summary,summary['measurement']):
        leaf=window['mmu']['leaf_wait']
        need(leaf['release_on_accept']==(case!='baseline') and leaf['release_count']==leaf['release_completed'],'leaf completion')
        if case=='baseline':need(leaf['release_count']==0,'baseline detached leaves')
    if base:
        need(base['input']==inp and base['metrics']['layout_sha256']==metrics['layout_sha256'],'unpaired data or physical layout')
        for key in ('warmup_instructions','measured_instructions','measured_pim'):
            need(base['metrics'][key]==metrics[key],'different work')
    result=dict(status='accepted',time=now(),case=case,attempt=str(folder.relative_to(OUT)),input=inp,metrics=metrics,
                measured_releases=summary['measurement']['mmu']['leaf_wait']['release_count'])
    if case in PTW_CASES:
        need(combo and combo['input']==inp,'MSHR+release input mismatch')
        original=load(OUT/combo['attempt']/'output.json')['summary']
        result['ptw']=ptw_metrics(summary,original,case)
    return result


def admit(window,case):
    while True:
        free=available()
        # Give existing full-token timing lanes priority during expensive layout setup.
        others=[n for n in ('pim-full64-baseline-timing-20261117','pim-full64-mshr-release-timing-20261117') if active(n)]
        if free>=33*GIB and not others:return
        save(OUT/'state.json',dict(status='waiting_for_capacity',window=window,case=case,
             time=now(),available=free,earlier_lanes=others))
        time.sleep(15)


def run():
    cg=limits(UNIT,18)
    gates=load(ROOT/'replay-gates.json')
    need(gates['status']=='passed' and sha(BIN)==gates['binary_sha256'] and sha(PIPE)==gates['pipeline_sha256'],'replay gate identity')
    configs={'baseline':CFG,CONTROL:COMBO,**{v:write_config(COMBO,v,ROOT) for v in PTW_CASES}}
    ref=load(ROOT/'gate-256g-mshr-release-streaming.json')['summary']
    gates_ptw={}
    for case in PTW_CASES:
        dest=OUT/('short-'+case+'.json')
        monitored([BIN,PIPE,configs[case],GATE,dest],OUT/('short-'+case+'.log'),cg,timeout=300,reserve_bytes=16*GIB)
        test=load(dest)['summary']
        need(test['measurement']['retired']==15872 and test['measurement']['warmup_instructions']==512,'short ROI mismatch')
        gates_ptw[case]=dict(config_sha256=sha(configs[case]),metrics=ptw_metrics(test,ref,case))
    save(OUT/'short-ptw.json',dict(status='passed',formal=False,cases=gates_ptw))
    save(OUT/'state.json',dict(status='waiting_for_accepted_72b_trace',time=now(),windows=list(WINS),cases=list(CASES)))
    while not (DATA/'capture.json').is_file() or not TRACE.is_file():
        need(not (ROOT/'capture-failure.json').exists() and not (ROOT/'stream-failure.json').exists(),'capture failed')
        time.sleep(10)
    _,plan,units,_,_=describe()
    save(OUT/'plan.json',plan)
    results={c:{} for c in CASES}
    for window in WINS:
        job=job_for(units[window])
        for case in CASES:
            target=OUT/window/case;target.mkdir(parents=True,exist_ok=True)
            proof=target/'accepted.json'
            if proof.exists():
                r=load(proof)
                need(sha(OUT/r['attempt']/'output.json')==r['metrics']['output_sha256'],'changed accepted output')
            while not proof.exists():
                admit(window,case)
                folder=target/str(time.time_ns());folder.mkdir()
                os.mkfifo(folder/'input.fifo',0o600)
                producer='pim-qwen72b-sample-feed-'+folder.name
                systemd(producer,20,'feed',window,str(folder))
                try:
                    save(OUT/'state.json',dict(status='running',window=window,case=case,time=now(),attempt=str(folder)))
                    env={**os.environ,'LD_PRELOAD':'/usr/lib/x86_64-linux-gnu/libjemalloc.so.2',
                         'MALLOC_CONF':'narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0',
                         'PIM_HOST_INSTRUCTION_LIMIT':str(job['end']-job['warmup_begin']),
                         'PIM_HOST_ASYNC_TRACE':'0','PIM_HOST_TYPED_TRACE':'0'}
                    cmd=[str(BIN),str(PIPE),str(configs[case]),'-',str(folder/'output.json')]
                    shell='exec '+shlex.join(cmd)+' < '+shlex.quote(str(folder/'input.fifo'))
                    runtime=monitored(['/bin/bash','-c',shell],folder/'sim.log',cg,env=env,state=folder/'runtime.json',
                                      label=window+'/'+case,reserve_bytes=16*GIB,timeout=float('inf'))
                    while not (folder/'input.json').exists() and active(producer):time.sleep(.5)
                    r=check_case(folder,case,job,results['baseline'].get(window),results[CONTROL].get(window))
                    r['config_sha256']=sha(configs[case])
                    r['runtime']=runtime
                    save(proof,r)
                except HostMemoryReserveReached as exc:
                    save(folder/'interruption.json',dict(time=now(),available=exc.available,reserve=16*GIB))
                    time.sleep(20)
                except Exception:
                    save(folder/'failure.json',dict(time=now(),traceback=traceback.format_exc()))
                    raise
                finally:
                    if active(producer):subprocess.run(['systemctl','--user','stop',producer+'.service'],check=True)
            results[case][window]=load(proof)
        base=results['baseline'][window]['metrics']['measured_cycles']
        other=results['mshr-release'][window]['metrics']['measured_cycles']
        save(OUT/window/'pair.json',dict(window=window,baseline_cycles=base,oracle_cycles=other,
             speedup=base/other,cycle_reduction_pct=100*(1-other/base)))
    weighted={case:sum(units[n]['expansion_factor']*r['metrics']['measured_cycles'] for n,r in by_window.items())
              for case,by_window in results.items()}
    save(OUT/'state.json',dict(status='completed',time=now(),results=len(WINS)*len(CASES),cases=list(CASES),weighted_cycles=weighted,
         sampled_token_speedup=weighted['baseline']/weighted[CONTROL],speedup_vs_mshr_release={v:weighted[CONTROL]/weighted[v] for v in PTW_CASES},
         plan_sha256=sha(OUT/'plan.json')))


if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='start':
        need(not OUT.exists() and (ROOT/'replay-gates.json').is_file(),'already registered or missing gates')
        OUT.mkdir(mode=0o700)
        (ROOT/'trace-mount').mkdir(mode=0o700,exist_ok=True)
        systemd(UNIT,18,'run')
    elif mode=='run':
        try:run()
        except Exception:
            save(OUT/'state.json',dict(status='failed',time=now(),traceback=traceback.format_exc()))
            raise
    elif mode=='feed':
        window,folder=sys.argv[2],Path(sys.argv[3]).resolve()
        need(window in WINS and folder.parent.parent==OUT/window and folder.name.isdecimal(),'unexpected feed path')
        limits('pim-qwen72b-sample-feed-'+folder.name,20)
        try:feed(window,folder)
        except Exception:
            save(folder/'feed-failure.json',dict(time=now(),traceback=traceback.format_exc()))
            raise
    else:raise ValueError('unknown action')
