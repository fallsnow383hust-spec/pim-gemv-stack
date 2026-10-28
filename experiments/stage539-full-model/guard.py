"""Bounded, single-job runner. Preserve trigger samples before stopping own PGID."""
import datetime
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import time
import shutil
import threading

GIB=1<<30
_lock=threading.RLock()
_active=set()
STOP=threading.Event()

def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def write_json(path, value):
    with _lock:
        temp=path.with_suffix(path.suffix+'.tmp')
        temp.write_text(json.dumps(value,indent=2)+'\n')
        temp.replace(path)

def pid_info(pid):
    path=Path('/proc')/str(pid)
    raw=(path/'stat').read_text(); fields=raw[raw.rfind(')')+2:].split()
    status={line.split(':')[0]:line.split(':',1)[1].strip()
            for line in (path/'status').read_text().splitlines()}
    return {'pid':pid,'ppid':int(fields[1]),'pgid':int(fields[2]),'sid':int(fields[3]),
            'start_ticks':int(fields[19]),
            'rss':int(status.get('VmRSS','0 kB').split()[0])*1024,
            'swap':int(status.get('VmSwap','0 kB').split()[0])*1024}

def snapshot(root,pgid=None):
    mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()
         if l.startswith(('MemAvailable:','SwapFree:'))}
    processes=[];combined=[]
    with _lock:groups=set(_active)
    if pgid or groups:
        for p in Path('/proc').iterdir():
            if not p.name.isdigit():continue
            try:
                info=pid_info(int(p.name))
                if info['pgid']==pgid and info['sid']==pgid: processes.append(info)
                if info['pgid'] in groups and info['sid']==info['pgid']:combined.append(info)
            except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    return {'time':stamp(),'disk_free':shutil.disk_usage(root).free,
            'MemAvailable':mem['MemAvailable'],'processes':processes,
            'job_rss':sum(p['rss'] for p in processes),'job_swap':sum(p['swap'] for p in processes),
            'combined_rss':sum(p['rss'] for p in combined)+pid_info(os.getpid())['rss'],
            'combined_swap':sum(p['swap'] for p in combined)+pid_info(os.getpid())['swap']}

def guard_reason(s):
    if STOP.is_set():return 'controller_abort_after_preserved_failure'
    if s['disk_free'] < 115*GIB:return 'disk_free_below_115GiB'
    if s['MemAvailable'] < 32*GIB:return 'system_available_below_32GiB'
    if s['job_rss'] >= 8*GIB:return 'job_RSS_reached_8GiB'
    if s['job_swap'] != 0:return 'job_swap_nonzero'
    if s.get('combined_rss',0)>=8*GIB:return 'combined_RSS_reached_8GiB'
    if s.get('combined_swap',0)!=0:return 'combined_swap_nonzero'
    return None

def run(root,name,argv,timeout=180,env=None,pass_fds=(),sanitizer=False):
    directory=root/'runs'/name
    directory.mkdir(parents=True,exist_ok=False)
    before=snapshot(root)
    reason=guard_reason(before)
    write_json(directory/'before.json',before)
    if reason:
        write_json(directory/'failure.json',{'reason':reason,'snapshot':before,'phase':'admission'})
        raise RuntimeError(reason)
    # Avoid preexec_fn in the multithreaded simulation scheduler. prlimit execs
    # the command with the same fresh PID/session and inherited perf-control FDs.
    limited_argv=['prlimit','--core=0']+([] if sanitizer else ['--as='+str(12*GIB)])+['--']+argv
    started=time.monotonic()
    with (directory/'stdout.log').open('w') as out,(directory/'stderr.log').open('w') as err:
        p=subprocess.Popen(limited_argv,stdout=out,stderr=err,stdin=subprocess.DEVNULL,
             cwd=root,env=env,start_new_session=True,pass_fds=pass_fds)
        with _lock:_active.add(p.pid)
        try: identity=pid_info(p.pid)
        except (FileNotFoundError,ProcessLookupError):identity={'pid':p.pid,'exited_before_identity':True}
        write_json(directory/'launch.json',{'time':stamp(),'argv':argv,'identity':identity,
            'rlimit_as_gib':None if sanitizer else 12,'sanitizer_shadow_va_exception':sanitizer})
        peak=0; failure=None; sample=None; last_disk=0
        with (directory/'resources.jsonl').open('w') as samples:
            while p.poll() is None:
                sample=snapshot(root,p.pid);peak=max(peak,sample['job_rss'])
                samples.write(json.dumps(sample)+'\n');samples.flush()
                write_json(root/'resources-current.json',sample)
                failure=guard_reason(sample)
                if time.monotonic()-started > timeout:failure='job_timeout'
                if time.monotonic()-last_disk > 5:
                    size=sum(x.stat().st_size for x in root.rglob('*') if x.is_file())
                    if size >= 512*1024**2:failure='new_directory_reached_512MiB'
                    last_disk=time.monotonic()
                if failure:
                    write_json(directory/'failure.json',{'reason':failure,'snapshot':sample,'elapsed':time.monotonic()-started})
                    # p owns a fresh session; kill only its verified original group.
                    try:
                        now=pid_info(p.pid)
                        if now.get('start_ticks')==identity.get('start_ticks') and now['pgid']==p.pid and now['sid']==p.pid:
                            os.killpg(p.pid,signal.SIGTERM)
                    except (FileNotFoundError,ProcessLookupError):pass
                    try:p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        now=pid_info(p.pid)
                        if now.get('start_ticks')==identity.get('start_ticks'):os.killpg(p.pid,signal.SIGKILL)
                        p.wait(timeout=5)
                    break
                time.sleep(.25)
        code=p.wait()
    result={'time':stamp(),'argv':argv,'returncode':code,'seconds':time.monotonic()-started,
            'peak_tree_rss':peak,'failure':failure,'last_sample':sample}
    write_json(directory/'result.json',result)
    with _lock:_active.discard(p.pid)
    if code or failure:raise RuntimeError(name+' failed: '+str(failure or code))
    return result
