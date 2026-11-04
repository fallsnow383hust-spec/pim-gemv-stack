"""Bounded eight-lane scheduler. A started case is never automatically replayed."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import time
import traceback
from common import BASE, configs, read, save, sha, verify

ROOT=Path(__file__).resolve().parent
PLAN=read(ROOT/'manifest.json')
CG=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
MIB=1<<20;GIB=1<<30
STOP=threading.Event();ADMIT=threading.Lock();LOCK=threading.RLock()
ACTIVE={};FAILURES=[];FINISHED=[]
PEAK=dict(rss=0,ram=0,cgroup=0,available=2**63,samples=0,concurrent=0)
START=time.monotonic()


def identity(pid,cpu=None):
    d=Path('/proc')/str(pid)
    until=time.monotonic()+4
    while cpu is not None and os.sched_getaffinity(pid)!={cpu} and time.monotonic()<until:time.sleep(.01)
    affinity=sorted(os.sched_getaffinity(pid))
    if cpu is not None:assert affinity==[cpu]
    return dict(pid=pid,start_ticks=int((d/'stat').read_text().rsplit(')',1)[1].split()[19]),
                command=(d/'cmdline').read_bytes().replace(b'\0',b' ').decode(),
                pgid=os.getpgid(pid),sid=os.getsid(pid),affinity=affinity)


def snapshot():
    with LOCK:
        rss=0;pids=[]
        for pid in (CG/'cgroup.procs').read_text().split():
            try:
                lines=Path('/proc',pid,'status').read_text().splitlines()
                rss+=int(next(x for x in lines if x.startswith('VmRSS:')).split()[1])*1024
                assert int(next(x for x in lines if x.startswith('VmSwap:')).split()[1])==0
                pids.append(int(pid))
            except (FileNotFoundError,ProcessLookupError,StopIteration):pass
        ram=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file() and not p.is_symlink())
        available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
        current=int((CG/'memory.current').read_text())
        swapmax=(CG/'memory.swap.max').read_text().strip();swap=int((CG/'memory.swap.current').read_text())
        row=dict(utc=time.time(),rss=rss,ram=ram,cgroup=current,available=available,swap=swap,
                 swapmax=swapmax,pids=pids,active=dict(ACTIVE))
        # Save the triggering observation before checking limits.
        with (ROOT/'resources.jsonl').open('a') as out:out.write(__import__('json').dumps(row)+'\n')
        assert swapmax=='0' and swap==0
        assert rss+ram<8*GIB and ram<512*MIB and available>=32*GIB,(rss,ram,available)
        PEAK.update(rss=max(PEAK['rss'],rss),ram=max(PEAK['ram'],ram),cgroup=max(PEAK['cgroup'],current),
                    available=min(PEAK['available'],available),samples=PEAK['samples']+1,
                    concurrent=max(PEAK['concurrent'],len(ACTIVE)))
        save(ROOT/'state.json',dict(utc=time.time(),active=dict(ACTIVE),finished=list(FINISHED),
                                   failed=list(FAILURES),total=len(PLAN['cases']),peak=PEAK,
                                   elapsed=time.monotonic()-START,controller=CONTROLLER))
        return row


def guard():
    try:
        while not STOP.is_set():
            snapshot()
            if (ROOT/'stop-request.json').exists():raise RuntimeError('local independent audit requested stop')
            if time.monotonic()-START>PLAN['wall_seconds']:raise TimeoutError('campaign wall limit')
            STOP.wait(5)
    except Exception:
        save(ROOT/'guard-failure.json',dict(error=traceback.format_exc(),utc=time.time(),peak=PEAK));STOP.set()


def execute(model,mode,lane,gate=False,stock=False):
    tag=f'{model}-{mode["name"]}' if not gate else 'gate-'+mode['name']+('-stock' if stock else '')
    dst=ROOT/'cases'/tag;dst.mkdir(parents=True,exist_ok=False)
    spec=dict(PLAN['models'][model]);ref=read(ROOT/(model+'-reference.json'))
    if gate:spec['job']=PLAN['gate']['job']
    cfg,mmu=configs(ref,mode);save(dst/'config.json',cfg);(dst/'mmu.cfg').write_text(mmu)
    sc,pc=8+lane*2,9+lane*2
    env=dict(os.environ,FULL_MODE=mode['name'],PREF_ROI=str(spec['job']['begin']-spec['job']['warmup_begin']),
             FULL_PROD_CPU=str(pc),FULL_PRODUCER_RESULT=str(dst/'producer.json'),
             PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    if mode['observe']:env['QD_OBSERVE']='1'
    else:env.pop('QD_OBSERVE',None)
    producer=['cat',str(ROOT/'gate.jsonl')] if gate else [
        'python3','-B',str(ROOT/'stream_native.py'),str(ROOT/(model+'-settings.json')),str(ROOT/(model+'-job.json'))]
    binary='stock' if stock else 'experiment'
    fd=os.memfd_create('llm-full-matrix-sim');os.fchmod(fd,0o700)
    with (ROOT/binary).open('rb') as src,os.fdopen(os.dup(fd),'wb') as out:shutil.copyfileobj(src,out)
    pro=sim=None;started=None
    try:
        reserve=(4400 if model=='qwen7b' else 1500)*MIB
        while True:
            ADMIT.acquire()
            try:
                row=snapshot()
                if STOP.is_set():raise RuntimeError('guard stopped admission')
                if row['cgroup']+reserve<7350*MIB and row['rss']+row['ram']+reserve<8*GIB and row['available']-reserve>=32*GIB:break
            except BaseException:ADMIT.release();raise
            ADMIT.release();time.sleep(2)
        try:
            started=time.monotonic()
            with (dst/'sim.log').open('xb') as log,(dst/'input.log').open('xb') as inp:
                pro=subprocess.Popen(['taskset','-c',str(pc),*producer],env=env,stdout=subprocess.PIPE,stderr=inp,start_new_session=True)
                sim=subprocess.Popen(['taskset','-c',str(sc),f'/proc/self/fd/{fd}',str(dst/'config.json'),str(dst/'mmu.cfg'),'-',str(dst/'output.json')],
                    env=env,cwd=dst,stdin=pro.stdout,stdout=log,stderr=log,pass_fds=(fd,),start_new_session=True)
                pro.stdout.close()
                launch=dict(utc=time.time(),sim=identity(sim.pid,sc),producer=identity(pro.pid,pc),model=model,mode=mode['name'],gate=gate)
                save(dst/'launch.json',launch)
                with LOCK:ACTIVE[tag]=launch
                while not (dst/'layout-ready').exists():
                    if STOP.is_set() or sim.poll() is not None or pro.poll() not in (None,0) or time.monotonic()-started>600:
                        raise RuntimeError('loading failed or timed out')
                    time.sleep(.2)
                save(dst/'loaded.json',snapshot())
        finally:ADMIT.release()
        while sim.poll() is None or pro.poll() is None:
            if sim.poll() not in (None,0) or pro.poll() not in (None,0):raise RuntimeError(f'child exit {sim.poll()}/{pro.poll()}')
            if STOP.is_set() or time.monotonic()-started>12*3600:raise RuntimeError('guard or per-case wall limit')
            time.sleep(1 if gate else 3)
        assert sim.returncode==pro.returncode==0
        result=dict(stock=True) if stock else verify(dst,model,mode,spec,ref,gate)
        result.update(utc=time.time(),seconds=time.monotonic()-started,binary=sha(ROOT/binary),case=tag,gate=gate)
        result['evidence']={p.name:sha(p) for p in dst.iterdir() if p.is_file()}
        save(dst/'accepted.json',result)
        if not gate:
            with LOCK:FINISHED.append(tag)
        print('ACCEPTED',tag,result.get('metrics',{}).get('cycles'),flush=True)
        return result
    except Exception:
        error=dict(case=tag,utc=time.time(),error=traceback.format_exc(),started=started is not None)
        save(dst/'failure.json',error)
        with LOCK:FAILURES.append(error)
        raise
    finally:
        for child in (sim,pro):
            if child is not None and child.poll() is None:child.kill();child.wait()
        with LOCK:ACTIVE.pop(tag,None)
        os.close(fd)


def gates():
    execute('smollm17',BASE,0,gate=True,stock=True)
    execute('smollm17',BASE,0,gate=True)
    a=read(ROOT/'cases/gate-base-stock/output.json');b=read(ROOT/'cases/gate-base/output.json')
    assert a==b,'combined build changed baseline output'
    assert b==read(ROOT/'gate-original-output.json'),'frozen historical gate changed'
    for mode in PLAN['modes']:
        execute('smollm17',mode,0,gate=True)
        name=mode['name']
        if (ROOT/('golden-'+name+'.json')).exists():
            actual=read(ROOT/'cases'/('gate-'+name)/'output.json')
            assert actual==read(ROOT/('golden-'+name+'.json')),name+' historical gate changed'
    save(ROOT/'gate-passed.json',dict(utc=time.time(),cases=len(PLAN['modes'])+2,exact_baseline=True,
                                    historic_gates=PLAN['historic_gates']))


def lane(number,jobs):
    while not STOP.is_set():
        try:model,name=jobs.get_nowait()
        except queue.Empty:return
        try:execute(model,next(m for m in PLAN['modes'] if m['name']==name),number)
        except Exception:
            # Preserve failure, skip this started case, continue independent jobs.
            print('FAILED',model,name,flush=True)
        finally:jobs.task_done()


CONTROLLER=identity(os.getpid())


def main():
    assert os.sched_getaffinity(0)==set(range(8,24))
    for name,h in PLAN['files'].items():assert sha(ROOT/name)==h,name
    assert sha(ROOT/'experiment')==read(ROOT/'build.json')['experiment']
    save(ROOT/'controller-launch.json',CONTROLLER)
    watcher=threading.Thread(target=guard,daemon=True);watcher.start()
    try:
        gates()
        jobs=queue.Queue()
        for item in PLAN['cases']:jobs.put(item)
        with ThreadPoolExecutor(max_workers=8) as pool:
            tasks=[pool.submit(lane,n,jobs) for n in range(8)]
            for task in tasks:task.result()
        assert not STOP.is_set(),'guard stopped the campaign'
        assert not FAILURES and len(FINISHED)==len(PLAN['cases']),'some cases failed or did not run'
        for model in PLAN['models']:
            rows=[read(ROOT/'cases'/f'{model}-{m["name"]}'/'accepted.json') for m in PLAN['modes']]
            assert len({r['physical_order'] for r in rows})==1,'physical address stream changed'
        save(ROOT/'complete.json',dict(utc=time.time(),cases=len(FINISHED),peak=PEAK,seconds=time.monotonic()-START))
    except Exception:save(ROOT/'failure.json',dict(utc=time.time(),error=traceback.format_exc(),peak=PEAK));raise
    finally:STOP.set();watcher.join();snapshot()


if __name__=='__main__':main()
