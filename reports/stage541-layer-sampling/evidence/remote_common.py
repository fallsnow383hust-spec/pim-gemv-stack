"""Bounded RAM workspace and exact process identities for this campaign only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

ROOT=Path('/dev/shm/pim-stage541-20261029-v1')
SERVER=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
GIB=1024**3

def stamp():return time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def write_json(path,value):
    path=Path(path)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,separators=(',',':'),allow_nan=False)+'\n')
    tmp.replace(path)

def identity(pid):
    p=Path(f'/proc/{pid}')
    st=(p/'stat').read_text().split(') ',1)[1].split()
    return dict(pid=pid,start_ticks=int(st[19]),pgid=int(st[2]),sid=int(st[3]),
                command=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode())

def tree(root_pid):
    parents={}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try: parents[int(p.name)]=int((p/'stat').read_text().split(') ',1)[1].split()[1])
        except (OSError,ValueError):pass
    ids={root_pid}
    while True:
        found={pid for pid,ppid in parents.items() if ppid in ids}
        if found <= ids:break
        ids|=found
    return ids

def snapshot(root_pid=None):
    root_pid=root_pid or os.getpid()
    out=dict(time=stamp(),disk_free_bytes=shutil.disk_usage(SERVER).free,processes={})
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):out['available_memory_bytes']=int(line.split()[1])*1024
    for pid in tree(root_pid):
        try:
            stat={}
            for line in Path(f'/proc/{pid}/status').read_text().splitlines():
                if line.startswith(('VmRSS:','VmSwap:','VmSize:')):stat[line.split(':')[0]]=int(line.split()[1])*1024
            out['processes'][str(pid)]=stat
        except FileNotFoundError:pass
    out['ram_workspace_bytes']=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file())
    out['aggregate_rss_bytes']=sum(p.get('VmRSS',0) for p in out['processes'].values())
    return out

def guard(s):
    if s['available_memory_bytes'] < 32*GIB:raise RuntimeError('system MemAvailable below 32 GiB')
    if s['aggregate_rss_bytes']+s['ram_workspace_bytes'] >= 8*GIB:
        raise RuntimeError('task RSS plus RAM workspace reached 8 GiB')
    if s['ram_workspace_bytes'] >= 512*1024**2:raise RuntimeError('RAM workspace reached 512 MiB')
    if any(p.get('VmSwap',0) for p in s['processes'].values()):raise RuntimeError('task process swap detected')

def stop(proc, recorded):
    if proc.poll() is not None:return
    now=identity(proc.pid)
    if now!=recorded:raise RuntimeError('refusing to signal a changed process identity')
    os.killpg(recorded['pgid'],signal.SIGTERM)
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if identity(proc.pid)!=recorded:raise RuntimeError('process identity changed before KILL')
        os.killpg(recorded['pgid'],signal.SIGKILL);proc.wait(timeout=5)

def executable_fd(path):
    fd=os.memfd_create('stage541-executable')
    with Path(path).open('rb') as source,os.fdopen(os.dup(fd),'wb') as dest:shutil.copyfileobj(source,dest)
    os.fchmod(fd,0o700)
    return fd

def bounded_command(label,argv,timeout,cwd=None,pass_fds=()):
    d=ROOT/'build-runs'/label;d.mkdir(parents=True,exist_ok=False)
    start=time.monotonic();p=None;ident=None;peak=0;minimum=2**64
    result=dict(argv=argv,time=stamp(),status='failed')
    try:
        guard(snapshot())
        with (d/'log.txt').open('wb') as log:
            p=subprocess.Popen(argv,stdout=log,stderr=log,stdin=subprocess.DEVNULL,
                 cwd=cwd,start_new_session=True,pass_fds=pass_fds)
            ident=identity(p.pid);result['identity']=ident
            while p.poll() is None:
                s=snapshot();guard(s);peak=max(peak,s['aggregate_rss_bytes']);minimum=min(minimum,s['available_memory_bytes'])
                write_json(ROOT/'resources-current.json',s)
                if time.monotonic()-start>timeout:raise TimeoutError(label)
                if (d/'log.txt').stat().st_size>4*1024**2:raise RuntimeError('build log cap')
                time.sleep(1)
            if p.returncode:raise RuntimeError(f'{label} exited {p.returncode}')
        result['status']='passed'
    except BaseException as exc:
        result['error']=repr(exc)
        if p is not None and ident is not None:stop(p,ident)
    result.update(seconds=time.monotonic()-start,returncode=None if p is None else p.returncode,
                  peak_rss_bytes=peak,min_available_bytes=minimum,child_reaped=p is None or p.poll() is not None)
    write_json(d/'result.json',result)
    if result['status']!='passed':raise RuntimeError(result)
    return result
