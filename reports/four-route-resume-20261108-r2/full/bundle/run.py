"""Bounded eight-lane scheduler. A started case is never automatically replayed."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import queue
import shutil
import stat
import subprocess
import threading
import time
import traceback
from common import BASE, configs, read, save, sha, verify

ROOT=Path(__file__).resolve().parent
PLAN=read(ROOT/'manifest.json')
POLICY=PLAN.get('resource_policy', {})
CG=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
MIB=1<<20;GIB=1<<30
MEMORY_LIMIT=POLICY.get('memory_limit_bytes',8*GIB)
ADMISSION_LIMIT=POLICY.get('admission_limit_bytes',7350*MIB)
LAST_RESOURCE_LOG=0.0
STOP=threading.Event();ADMIT=threading.Lock();LOCK=threading.RLock()
ACTIVE={};FAILURES=[];FINISHED=[]
PEAK=dict(rss=0,ram=0,cgroup=0,available=2**63,samples=0,concurrent=0)
START=time.monotonic()


def identity(pid,cpu=None,expected_argv=None):
    d=Path('/proc')/str(pid)
    until=time.monotonic()+4
    while time.monotonic()<until:
        first=(d/'stat').read_text().rsplit(')',1)[1].split()
        raw=(d/'cmdline').read_bytes();affinity=sorted(os.sched_getaffinity(pid))
        pgid=os.getpgid(pid);sid=os.getsid(pid)
        second=(d/'stat').read_text().rsplit(')',1)[1].split()
        argv=[s.decode() for s in raw.rstrip(b'\0').split(b'\0')]
        if (first[19]==second[19] and second[0]!='Z' and raw and (cpu is None or affinity==[cpu])
                and (expected_argv is None or argv==expected_argv)):
            return dict(pid=pid,start_ticks=int(second[19]),command=raw.replace(b'\0',b' ').decode(),
                        pgid=pgid,sid=sid,affinity=affinity)
        time.sleep(.01)
    raise RuntimeError(f'could not verify live launch of child {pid}')


def ram_bytes():
    total=0
    for directory,_,files in os.walk(ROOT):
        for name in files:
            try:entry=(Path(directory)/name).lstat()
            except FileNotFoundError:continue  # an atomic receipt was committed
            if stat.S_ISREG(entry.st_mode):total+=entry.st_size
    return total


def snapshot():
    global LAST_RESOURCE_LOG
    with LOCK:
        rss=0;pids=[]
        for pid in (CG/'cgroup.procs').read_text().split():
            try:
                lines=Path('/proc',pid,'status').read_text().splitlines()
                rss+=int(next(x for x in lines if x.startswith('VmRSS:')).split()[1])*1024
                assert int(next(x for x in lines if x.startswith('VmSwap:')).split()[1])==0
                pids.append(int(pid))
            except (FileNotFoundError,ProcessLookupError,StopIteration):pass
        ram=ram_bytes()
        available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
        current=int((CG/'memory.current').read_text())
        swapmax=(CG/'memory.swap.max').read_text().strip();swap=int((CG/'memory.swap.current').read_text())
        row=dict(utc=time.time(),rss=rss,ram=ram,cgroup=current,available=available,swap=swap,
                 swapmax=swapmax,pids=pids,active=sorted(ACTIVE),limit=MEMORY_LIMIT)
        # Save the triggering observation before checking limits.
        ok=swapmax=='0' and swap==0 and rss+ram<MEMORY_LIMIT and ram<512*MIB and available>=32*GIB
        if not ok or time.monotonic()-LAST_RESOURCE_LOG>=5:
            with (ROOT/'resources.jsonl').open('a') as out:out.write(__import__('json').dumps(row)+'\n')
            LAST_RESOURCE_LOG=time.monotonic()
        assert ok,row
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
            alive=ROOT/'collector-alive.json'
            assert alive.exists() and time.time()-read(alive)['time']<1800, 'collector absent 30 minutes'
            if (ROOT/'stop-request.json').exists():raise RuntimeError('local independent audit requested stop')
            if time.monotonic()-START>PLAN['wall_seconds'] or time.time()>=PLAN.get('deadline_utc',float('inf')):
                raise TimeoutError('campaign wall limit')
            STOP.wait(5)
    except Exception:
        save(ROOT/'guard-failure.json',dict(error=traceback.format_exc(),utc=time.time(),peak=PEAK));STOP.set()


def execute(model,mode,lane,gate=False,stock=False):
    tag=f'{model}-{mode["name"]}' if not gate else 'gate-'+mode['name']+('-stock' if stock else '')
    dst=ROOT/'cases'/tag;dst.mkdir(parents=True,exist_ok=False)
    spec=dict(PLAN['models'][model]);ref=read(ROOT/(model+'-reference.json'))
    if gate:spec['job']=PLAN['gate']['job']
    cfg,mmu=configs(ref,mode);save(dst/'config.json',cfg);(dst/'mmu.cfg').write_text(mmu)
    sc,pc=10+lane*2,11+lane*2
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
                if row['cgroup']+reserve<ADMISSION_LIMIT and row['rss']+row['ram']+reserve<MEMORY_LIMIT and row['available']-reserve>=32*GIB:break
            except BaseException:ADMIT.release();raise
            ADMIT.release();time.sleep(2)
        try:
            started=time.monotonic()
            with (dst/'sim.log').open('xb') as log,(dst/'input.log').open('xb') as inp:
                pro=subprocess.Popen(['taskset','-c',str(pc),*producer],env=env,stdout=subprocess.PIPE,stderr=inp,start_new_session=True)
                sim_argv=[f'/proc/self/fd/{fd}',str(dst/'config.json'),str(dst/'mmu.cfg'),'-',str(dst/'output.json')]
                sim=subprocess.Popen(['taskset','-c',str(sc),*sim_argv],
                    env=env,cwd=dst,stdin=pro.stdout,stdout=log,stderr=log,pass_fds=(fd,),start_new_session=True)
                pro.stdout.close()
                launch=dict(utc=time.time(),sim=identity(sim.pid,sc,sim_argv),producer=identity(pro.pid,pc,producer),model=model,mode=mode['name'],gate=gate)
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
        exits=dict(utc=time.time(),parent=os.getpid(),method='direct-child-wait',sim=sim.wait(),producer=pro.wait(),
                   sim_identity=launch['sim'],producer_identity=launch['producer'])
        save(dst/'exit.json',exits)
        assert exits['sim']==exits['producer']==0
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
    assert os.sched_getaffinity(0)=={10,11}
    for name,h in PLAN['files'].items():assert sha(ROOT/name)==h,name
    assert sha(ROOT/'experiment')==read(ROOT/'build.json')['experiment']
    if 'recovery' in PLAN:
        assert POLICY==read(ROOT/'resource-policy.json') and POLICY['explicit_user_approval']
        assert MEMORY_LIMIT==24*GIB and int((CG/'memory.max').read_text())==POLICY['service_memory_max_bytes']
        assert PLAN['deadline_utc']==PLAN['recovery']['first_started_utc']+72*3600 and time.time()<PLAN['deadline_utc']
        assert len(PLAN['cases'])==len(set(map(tuple,PLAN['cases'])))==33
        assert len(PLAN['campaign_cases'])==54 and len(PLAN['carried_cases'])==21
        assert set(map(tuple,PLAN['cases']))==set(map(tuple,PLAN['campaign_cases']))-set(map(tuple,PLAN['carried_cases']))
        with (ROOT/'attempt.once').open('x') as out:out.write(str(time.time())+'\n')
    save(ROOT/'controller-launch.json',CONTROLLER)
    watcher=threading.Thread(target=guard,daemon=True);watcher.start()
    try:
        if 'recovery' in PLAN:
            proof=read(ROOT/'gates-audit.json')
            assert proof['passed'] and proof['cases']==29 and proof['small_file_sha_checks']==277
            assert sha(ROOT/'experiment')==PLAN['recovery']['binary']
        else:gates()
        jobs=queue.Queue()
        for item in PLAN['cases']:jobs.put(item)
        with ThreadPoolExecutor(max_workers=1) as pool:
            tasks=[pool.submit(lane,n,jobs) for n in range(1)]
            for task in tasks:task.result()
        assert not STOP.is_set(),'guard stopped the campaign'
        assert not FAILURES and len(FINISHED)==len(PLAN['cases']),'some cases failed or did not run'
        for model in PLAN['models']:
            rows=[read(ROOT/'cases'/f'{m}-{mode}'/'accepted.json') for m,mode in PLAN['cases'] if m==model]
            rows.extend(read(ROOT/(m+'-'+mode+'-carried.json')) for m,mode in PLAN.get('carried_cases',[]) if m==model)
            assert len({r['physical_order'] for r in rows})==1,'physical address stream changed'
        save(ROOT/'complete.json',dict(utc=time.time(),cases=len(FINISHED),peak=PEAK,seconds=time.monotonic()-START))
    except Exception:save(ROOT/'failure.json',dict(utc=time.time(),error=traceback.format_exc(),peak=PEAK));raise
    finally:STOP.set();watcher.join();snapshot()


if __name__=='__main__':main()
