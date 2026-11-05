"""Adopt the current children without replay; keep one resource guard during handoff.

The old controller is suspended only after this guard is active. Its simulators
and producers keep running. Their zombie exit statuses remain available until
independent validation; only then is the suspended controller terminated.
"""
from concurrent.futures import ThreadPoolExecutor
import inspect
import json
import os
from pathlib import Path
import queue
import signal
import subprocess
import threading
import time
import traceback
import run as w

ROOT=w.ROOT
SPEC=w.read(ROOT/'handover.json')
OLD=SPEC['controller']
OLD_CG=Path(SPEC['cgroup'])
OLD_UNIT=SPEC['unit']
HANDOFF_UNIT=SPEC['next_unit']
CAP_FILE=ROOT/'resource-policy.json'
ORIGINAL_START=time.monotonic()-(time.time()-SPEC['campaign_started_utc'])
ADOPTED={};ADOPT_LOCK=threading.Lock();OLD_REAPED=False;OWNER=False;LAST_LOG=0.0


def match(expected,allow_zombie=False):
    p=Path('/proc')/str(expected['pid'])
    try:
        until=time.monotonic()+4
        while time.monotonic()<until:
            first=(p/'stat').read_text().rsplit(')',1)[1].split()
            command=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode()
            pid=expected['pid'];pgid=os.getpgid(pid);sid=os.getsid(pid);affinity=sorted(os.sched_getaffinity(pid))
            fields=(p/'stat').read_text().rsplit(')',1)[1].split()
            assert int(first[19])==int(fields[19])==expected['start_ticks']
            assert (pgid,sid,affinity)==(expected['pgid'],expected['sid'],expected['affinity'])
            if allow_zombie and fields[0]=='Z':return fields
            if command==expected['command']:return fields
            if command:raise AssertionError('process command changed')
            time.sleep(.01)  # cmdline can become empty just before the final Z state
        raise RuntimeError('could not establish a stable exit identity')
    except (FileNotFoundError,ProcessLookupError):return None


def policy():
    p=w.read(CAP_FILE)
    assert p['memory_limit_bytes'] in (8*w.GIB,24*w.GIB)
    assert p['wall_seconds'] in (20*3600,72*3600)
    assert p['min_available']==32*w.GIB and p['swap']==0 and p['ram_limit']==512*w.MIB
    if p['memory_limit_bytes']>8*w.GIB:assert p.get('explicit_user_approval') is True
    return p


def snapshot():
    global LAST_LOG
    with w.LOCK:
        p=policy();rss=0;cgbytes=0;pids=[];groups=[]
        for cg in (w.CG,OLD_CG):
            if not cg.exists():continue
            try:
                swapmax=(cg/'memory.swap.max').read_text().strip();swap=int((cg/'memory.swap.current').read_text())
                current=int((cg/'memory.current').read_text())
                group_pids=(cg/'cgroup.procs').read_text().split()
            except FileNotFoundError:
                if cg==OLD_CG and not cg.exists():continue
                raise
            assert swapmax=='0' and swap==0
            cgbytes+=current;groups.append(str(cg))
            for pid in group_pids:
                try:
                    lines=Path('/proc',pid,'status').read_text().splitlines()
                    rss+=int(next(s for s in lines if s.startswith('VmRSS:')).split()[1])*1024
                    assert int(next(s for s in lines if s.startswith('VmSwap:')).split()[1])==0
                    pids.append(int(pid))
                except (FileNotFoundError,ProcessLookupError,StopIteration):pass
        ram=sum(f.stat().st_size for f in ROOT.rglob('*') if f.is_file() and not f.is_symlink())
        available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
        row=dict(utc=time.time(),rss=rss,ram=ram,cgroup=cgbytes,available=available,swap=0,swapmax='0',pids=pids,
                 active=sorted(w.ACTIVE),groups=groups,limit=p['memory_limit_bytes'],
                 admission_limit=p['memory_limit_bytes']-650*w.MIB)
        if time.monotonic()-LAST_LOG>=5:
            with (ROOT/'resources.jsonl').open('a') as out:out.write(json.dumps(row)+'\n')
            LAST_LOG=time.monotonic()
        assert rss+ram<p['memory_limit_bytes'] and ram<p['ram_limit'] and available>=p['min_available'],row
        w.PEAK.update(rss=max(w.PEAK['rss'],rss),ram=max(w.PEAK['ram'],ram),cgroup=max(w.PEAK['cgroup'],cgbytes),
                      available=min(w.PEAK['available'],available),samples=w.PEAK['samples']+1,
                      concurrent=max(w.PEAK['concurrent'],len(w.ACTIVE)))
        if OWNER:w.save(ROOT/'state.json',dict(utc=time.time(),active=dict(w.ACTIVE),finished=list(w.FINISHED),failed=list(w.FAILURES),
               total=len(w.PLAN['cases']),peak=w.PEAK,elapsed=time.monotonic()-ORIGINAL_START,controller=w.CONTROLLER,
               resource_policy=p,adopted=list(ADOPTED)))
        return row


def old_cleanup():
    global OLD_REAPED
    with ADOPT_LOCK:
        if OLD_REAPED or not all(x.get('finished') for x in ADOPTED.values()):return
        fields=match(OLD)
        if fields is not None:
            assert fields[0] in ('T','t'),'old scheduler must remain suspended'
            os.kill(OLD['pid'],signal.SIGKILL)
        OLD_REAPED=True
        w.save(ROOT/'old-controller-drained.json',dict(utc=time.time(),controller=OLD,adopted=list(ADOPTED),
                 no_simulator_restart=True,reason='all original children exited and were inspected'))


def guard():
    try:
        while not w.STOP.is_set():
            snapshot()
            if time.monotonic()-ORIGINAL_START>policy()['wall_seconds']:raise TimeoutError('cumulative batch runtime limit')
            if (ROOT/'stop-request.json').exists():raise RuntimeError('independent collector requested stop')
            w.STOP.wait(3)
    except Exception:
        w.save(ROOT/'guard-failure.json',dict(utc=time.time(),error=traceback.format_exc(),peak=w.PEAK));w.STOP.set()
        # All old children belong to the verified task service; stop this group
        # on a guard failure, never a PID taken from history alone.
        if match(OLD) is not None:subprocess.run(['systemctl','--user','kill','--kill-whom=all','--signal=SIGKILL',OLD_UNIT+'.service'],timeout=20)


def adopt(tag,launch):
    dst=ROOT/'cases'/tag;model,mode_name=tag.split('-',1)
    mode=next(m for m in w.PLAN['modes'] if m['name']==mode_name)
    with w.LOCK:w.ACTIVE[tag]=launch
    try:
        while True:
            states={role:match(launch[role],allow_zombie=True) for role in ('sim','producer')}
            assert all(v is not None for v in states.values()),'adopted child disappeared before exit check'
            if all(v[0]=='Z' for v in states.values()):break
            if w.STOP.is_set():raise RuntimeError('guard stopped adoption')
            if time.time()-launch['utc']>12*3600:raise TimeoutError('adopted case exceeded original 12h budget')
            time.sleep(2)
        assert all(len(v)>=50 and int(v[49])==0 for v in states.values()),states
        result=w.verify(dst,model,mode,w.PLAN['models'][model],w.read(ROOT/(model+'-reference.json')))
        result.update(utc=time.time(),seconds=time.time()-launch['utc'],binary=SPEC['binary'],case=tag,gate=False,
                      adopted=True,exit_statuses={k:int(v[49]) for k,v in states.items()})
        result['evidence']={f.name:w.sha(f) for f in dst.iterdir() if f.is_file()}
        w.save(dst/'accepted.json',result)
        with w.LOCK:w.FINISHED.append(tag)
        print('ADOPTED ACCEPTED',tag,result['metrics']['cycles'],flush=True)
    except Exception:
        row=dict(case=tag,utc=time.time(),error=traceback.format_exc(),adopted=True)
        w.save(dst/'failure.json',row)
        with w.LOCK:w.FAILURES.append(row)
        w.STOP.set()
        raise
    finally:
        with w.LOCK:w.ACTIVE.pop(tag,None)
        ADOPTED[tag]['finished']=True
        if all(match(launch[role],True) is not None and match(launch[role],True)[0]=='Z' for role in ('sim','producer')):old_cleanup()


def prepare_worker():
    # Change only host admission and the previously allocated, unstarted case
    # directory. The simulator, inputs, configuration and audit code are unchanged.
    src=inspect.getsource(w.execute)
    old_limit="row['cgroup']+reserve<7350*MIB and row['rss']+row['ram']+reserve<8*GIB"
    if old_limit not in src:old_limit="row['cgroup']+reserve<ADMISSION_LIMIT and row['rss']+row['ram']+reserve<MEMORY_LIMIT"
    changes=[
        ('dst.mkdir(parents=True,exist_ok=False)', "dst.mkdir(parents=True,exist_ok=True)\n    assert not any((dst/n).exists() for n in ('launch.json','accepted.json','failure.json','output.json')),'case already started'"),
        (old_limit,"row['cgroup']+reserve<row['admission_limit'] and row['rss']+row['ram']+reserve<row['limit']")]
    for old,new in changes:assert src.count(old)==1;src=src.replace(old,new)
    compile(src,'<host-admission-only>','exec')
    exec(compile(src,'<host-admission-only>','exec'),w.__dict__)
    w.snapshot=snapshot;w.START=ORIGINAL_START


def work(lane,jobs,existing):
    if lane in existing:
        tag,launch=existing[lane];adopt(tag,launch)
    w.lane(lane,jobs)


def main():
    global OWNER
    assert w.sha(ROOT/'experiment')==SPEC['binary']
    assert w.sha(ROOT/'run.py')==w.PLAN['files']['run.py']
    assert w.read(ROOT/'gate-passed.json')['cases']==29
    before=w.read(ROOT/'state.json')
    w.PEAK.update(before['peak'])
    assert match(OLD) is not None
    # Start the replacement resource guard before suspending the original one.
    watcher=threading.Thread(target=guard,daemon=True);watcher.start()
    try:
        os.kill(OLD['pid'],signal.SIGSTOP)
        until=time.monotonic()+5
        while match(OLD)[0] not in ('T','t') and time.monotonic()<until:time.sleep(.01)
        assert match(OLD)[0] in ('T','t')
        OWNER=True
        existing={};completed=[]
        for model,name in w.PLAN['cases']:
            tag=model+'-'+name;dst=ROOT/'cases'/tag
            if (dst/'accepted.json').exists():completed.append(tag);continue
            if (dst/'failure.json').exists():raise RuntimeError('existing failure must be inspected, not replayed')
            if not (dst/'launch.json').exists():continue
            launch=w.read(dst/'launch.json')
            assert match(launch['sim'],True) is not None and match(launch['producer'],True) is not None
            lane=(launch['sim']['affinity'][0]-8)//2
            assert lane not in existing
            existing[lane]=(tag,launch);ADOPTED[tag]=dict(launch=launch,finished=False)
        assert len(existing)==SPEC['expected_active_cases'],existing
        w.FINISHED.extend(completed)
        jobs=queue.Queue()
        for model,name in w.PLAN['cases']:
            if model+'-'+name not in {*ADOPTED,*completed}:jobs.put((model,name))
        prepare_worker()
        w.save(ROOT/'controller-current.json',dict(unit=HANDOFF_UNIT,controller=w.CONTROLLER,previous=OLD,
               adopted=list(ADOPTED),remaining=jobs.qsize(),utc=time.time(),resource_policy=policy()))
        w.save(ROOT/'handover-started.json',dict(adopted=list(ADOPTED),old_suspended=True,
               simulator_restarts=0,unstarted_cases=jobs.qsize(),utc=time.time(),original_start_utc=SPEC['campaign_started_utc']))
        with ThreadPoolExecutor(max_workers=8) as pool:
            tasks=[pool.submit(work,lane,jobs,existing) for lane in range(8)]
            for task in tasks:task.result()
        assert not w.STOP.is_set() and not w.FAILURES and len(w.FINISHED)==len(w.PLAN['cases'])
        for model in w.PLAN['models']:
            rows=[w.read(ROOT/'cases'/f'{model}-{m["name"]}'/'accepted.json') for m in w.PLAN['modes']]
            assert len({r['physical_order'] for r in rows})==1
        old_cleanup()
        w.save(ROOT/'complete.json',dict(utc=time.time(),cases=len(w.FINISHED),peak=w.PEAK,
               seconds=time.monotonic()-ORIGINAL_START,host_handoff=True,resource_policy=policy()))
    except Exception:
        w.save(ROOT/'failure.json',dict(utc=time.time(),error=traceback.format_exc(),peak=w.PEAK));raise
    finally:
        w.STOP.set();watcher.join()
        # A failed handoff must not leave an unguarded suspended controller.
        if not OLD_REAPED and match(OLD) is not None:
            subprocess.run(['systemctl','--user','kill','--kill-whom=all','--signal=SIGKILL',OLD_UNIT+'.service'],timeout=30)
        snapshot()


if __name__=='__main__':main()
