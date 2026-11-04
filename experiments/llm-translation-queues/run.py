"""Eight isolated host lanes; layout admission accounts for transient memory peaks."""
from concurrent.futures import ThreadPoolExecutor,as_completed
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import traceback
from audit import read,save,sha,verify,config_mmu,config_json,MODES

ROOT=Path(__file__).resolve().parent
MIB=1<<20;GIB=1<<30
PLAN=read(ROOT/'manifest.json')
CG=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
STOP=threading.Event();ADMIT=threading.Lock();RESOURCE=threading.Lock()
PEAK=dict(rss=0,ram=0,cgroup=0,available=2**63,samples=0,concurrent=0)
ACTIVE=set()
def identity(p,cpu):
    end=time.monotonic()+4
    while os.sched_getaffinity(p.pid)!={cpu} and time.monotonic()<end:time.sleep(.01)
    d=Path('/proc')/str(p.pid)
    assert os.sched_getaffinity(p.pid)=={cpu}
    return dict(pid=p.pid,start_ticks=int((d/'stat').read_text().rsplit(')',1)[1].split()[19]),
                command=(d/'cmdline').read_bytes().replace(b'\0',b' ').decode(),pgid=os.getpgid(p.pid),sid=os.getsid(p.pid),affinity=[cpu])
def snapshot(log=True):
    with RESOURCE:
        rss=0;pids=[]
        for p in (CG/'cgroup.procs').read_text().split():
            try:
                lines=Path('/proc',p,'status').read_text().splitlines()
                rss+=int(next(x for x in lines if x.startswith('VmRSS:')).split()[1])*1024
                assert int(next(x for x in lines if x.startswith('VmSwap:')).split()[1])==0
                pids.append(int(p))
            except (FileNotFoundError,ProcessLookupError,StopIteration):pass
        ram=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file() and not p.is_symlink())
        available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
        current=int((CG/'memory.current').read_text())
        assert (CG/'memory.swap.max').read_text().strip()==(CG/'memory.swap.current').read_text().strip()=='0'
        assert rss+ram<8*GIB and ram<512*MIB and available>=32*GIB,(rss,ram,available)
        PEAK.update(rss=max(PEAK['rss'],rss),ram=max(PEAK['ram'],ram),cgroup=max(PEAK['cgroup'],current),
                    available=min(PEAK['available'],available),samples=PEAK['samples']+1,concurrent=max(PEAK['concurrent'],len(ACTIVE)))
        row=dict(utc=time.time(),rss=rss,ram=ram,cgroup=current,available=available,swap=0,pids=pids,active=sorted(ACTIVE))
        if log:
            with (ROOT/'resources.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
        return row
def guard():
    try:
        while not STOP.is_set():snapshot();STOP.wait(2)
    except Exception:save(ROOT/'guard-failure.json',dict(error=traceback.format_exc(),peak=PEAK));STOP.set()

def execute(model,mode,lane,gate=None,binary='experiment'):
    tag=f'{model}-{mode}' if gate is None else f'gate-{mode}-{binary}'
    dst=ROOT/tag;dst.mkdir(exist_ok=False)
    spec=dict(PLAN['models'][model]);ref=read(ROOT/(model+'-reference.json'))
    if gate:spec['job']=gate['job']
    save(dst/'config.json',config_json(ref['config'],mode))
    (dst/'mmu.cfg').write_text(config_mmu(ref['mmu'],mode))
    sc,pc=8+2*lane,9+2*lane
    env=dict(os.environ,CB_MODE=mode,CB_BANDS=str(ROOT/(model+'-bands.txt')),
             PREF_ROI=str(spec['job']['begin']-spec['job']['warmup_begin']),
             PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    if binary=='experiment':env['QD_OBSERVE']='1'
    producer=['cat',str(gate['file'])] if gate else ['gzip','-dc',str(ROOT/spec['file'])]
    p=s=None;fd=os.memfd_create('conflict-burst-sim');os.fchmod(fd,0o700)
    with (ROOT/binary).open('rb') as src,os.fdopen(os.dup(fd),'wb') as out:shutil.copyfileobj(src,out)
    start=time.monotonic()
    try:
        # Serialize only loading, not simulation. Reserve measured historical
        # peak plus headroom before admitting the next loader. Hard cgroup cap
        # and continuous guard remain active during and after admission.
        reserve=(4400 if model=='qwen7b' else 1500)*MIB
        while True:
            ADMIT.acquire()
            try:
                row=snapshot()
                if STOP.is_set():raise RuntimeError('guard stopped admission')
                if row['cgroup']+reserve<7350*MIB and row['rss']+row['ram']+reserve<8*GIB:break
            except BaseException:
                ADMIT.release();raise
            ADMIT.release();time.sleep(1)
        try:
            loading_started=time.monotonic()
            with (dst/'sim.log').open('xb') as log,(dst/'input.log').open('xb') as inp:
                p=subprocess.Popen(['taskset','-c',str(pc),*producer],env=env,stdout=subprocess.PIPE,stderr=inp,start_new_session=True)
                s=subprocess.Popen(['taskset','-c',str(sc),f'/proc/self/fd/{fd}',str(dst/'config.json'),str(dst/'mmu.cfg'),'-',str(dst/'output.json')],
                    env=env,cwd=dst,stdin=p.stdout,stdout=log,stderr=log,pass_fds=(fd,),start_new_session=True)
                p.stdout.close();ACTIVE.add(tag)
                save(dst/'launch.json',dict(utc=time.time(),sim=identity(s,sc),producer=identity(p,pc),model=model,mode=mode,gate=bool(gate)))
                while not (dst/'layout-ready').exists():
                    if STOP.is_set() or s.poll() is not None or time.monotonic()-loading_started>600:raise RuntimeError('loading failed/timeout')
                    time.sleep(.2)
                save(dst/'loaded.json',snapshot())
        finally:ADMIT.release()
        while s.poll() is None or p.poll() is None:
            if s.poll() not in (None,0) or p.poll() not in (None,0):raise RuntimeError(f'child exit: {s.poll()}/{p.poll()}')
            if STOP.is_set() or time.monotonic()-start>12*3600:raise RuntimeError('resource/case limit')
            time.sleep(1)
        assert s.returncode==p.returncode==0
        if binary=='experiment':result=verify(dst,model,mode,spec,ref,gate=bool(gate))
        else:result=dict(stock=True)
        result.update(seconds=time.monotonic()-start,utc=time.time(),binary=sha(ROOT/binary),input_sha256=sha(gate['file']) if gate else spec['sha256'])
        names=[p.name for p in dst.iterdir() if p.is_file()]
        result['evidence']={n:sha(dst/n) for n in names}
        save(dst/'accepted.json',result)
        print('ACCEPTED',tag,result.get('metrics',{}).get('cycles'),flush=True)
    except Exception:
        save(dst/'failure.json',dict(error=traceback.format_exc(),utc=time.time()));raise
    finally:
        for child in (s,p):
            if child and child.poll() is None:child.kill();child.wait()
        ACTIVE.discard(tag);os.close(fd)

def smoke():
    model='smollm17';limit=16384;warm=32;npim=0;dest=ROOT/'gate.jsonl'
    with gzip.open(ROOT/PLAN['models'][model]['file'],'rb') as f,dest.open('xb') as out:
        header=json.loads(next(f));header.update(host_instruction_limit=limit,measurement_begin_event_seq=warm,scope='observer equivalence gate')
        out.write(json.dumps(header).encode()+b'\n');out.write(next(f))
        for i in range(limit+1):
            line=next(f);out.write(line);npim+=warm<=i<limit and b'"event":"PIM_OP"' in line
    assert npim>0
    gate=dict(file=dest,job=dict(unit='gate',begin=warm,end=limit,warmup_begin=0,expected_pim=npim))
    execute(model,'base',0,gate,'stock')
    for mode in MODES:execute(model,mode,0,gate)
    a=read(ROOT/'gate-base-stock/output.json');b=read(ROOT/'gate-base-experiment/output.json')
    assert a==b,'output-only observer changed short control'
    save(ROOT/'gate-passed.json',dict(exact_output=True,cases=len(MODES)+1,pim=npim))
def main():
    assert os.sched_getaffinity(0)==set(range(8,24))
    for name,h in PLAN['files'].items():assert sha(ROOT/name)==h,name
    assert sha(ROOT/'experiment')==read(ROOT/'build.json')['experiment']
    for spec in PLAN['models'].values():assert sha(ROOT/spec['file'])==spec['sha256']
    thread=threading.Thread(target=guard,daemon=True);thread.start()
    try:
        smoke()
        jobs=[('qwen7b','base')]+[('smollm17',m) for m in MODES]+[('qwen7b',m) for m in MODES if m!='base']
        failures=[]
        with ThreadPoolExecutor(max_workers=8) as pool:
            def lane_work(lane):
                for m,mode in jobs[lane::8]:execute(m,mode,lane)
            work={pool.submit(lane_work,i):i for i in range(8)}
            for f in as_completed(work):
                try:f.result()
                except Exception:failures.append(dict(case=work[f],error=traceback.format_exc()));save(ROOT/'case-failures.json',failures)
        if failures:raise RuntimeError('case failure; do not rerun automatically')
        for m in PLAN['models']:
            rows=[read(ROOT/(m+'-'+mode)/'accepted.json') for mode in MODES]
            assert len({r['physical_order'] for r in rows})==1,'data address order changed'
        save(ROOT/'complete.json',dict(cases=len(MODES)*2,peak=PEAK,utc=time.time()))
    except Exception:save(ROOT/'failure.json',dict(error=traceback.format_exc(),peak=PEAK));raise
    finally:STOP.set();thread.join()
if __name__=='__main__':main()
