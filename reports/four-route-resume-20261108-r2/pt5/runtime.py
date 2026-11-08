"""One isolated five-level case; explicit parent waits and immutable attempt paths."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from validate import validate

ROOT=Path(__file__).resolve().parent
GIB=1024**3


def read(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,v):
    p=Path(p);q=p.with_suffix(p.suffix+'.writing')
    q.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n');q.replace(p)


def identity(pid):
    p=Path('/proc')/str(pid)
    until=time.monotonic()+4
    while time.monotonic()<until:
        a=(p/'stat').read_text().rsplit(')',1)[1].split()
        command=(p/'cmdline').read_bytes().replace(bytes([0]),b' ').decode()
        b=(p/'stat').read_text().rsplit(')',1)[1].split()
        if a[19]==b[19] and command and b[0]!='Z':
            return dict(pid=pid,start_ticks=int(b[19]),pgid=int(b[2]),sid=int(b[3]),command=command,
                        affinity=sorted(os.sched_getaffinity(pid)),cgroup=(p/'cgroup').read_text())
        time.sleep(.01)
    raise RuntimeError('stable process identity unavailable')


def stop(proc, ident):
    if proc.poll() is not None:return
    if identity(proc.pid)!=ident:raise RuntimeError('cleanup identity mismatch; no signal issued')
    os.killpg(ident['pgid'],15)
    proc.wait(timeout=15)


def snapshot():
    cg=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().split('::',1)[1].strip().lstrip('/')
    memory=int(next(s.split()[1] for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:')))*1024
    rss=0;swapped=0
    for pid in (cg/'cgroup.procs').read_text().split():
        try:
            for line in Path('/proc',pid,'status').read_text().splitlines():
                if line.startswith('VmRSS:'):rss+=int(line.split()[1])*1024
                if line.startswith('VmSwap:'):swapped+=int(line.split()[1])*1024
        except FileNotFoundError:pass
    used=0
    for p in ROOT.rglob('*'):
        try:
            if p.is_file():used+=p.stat().st_size
        except FileNotFoundError:pass
    disk=os.statvfs('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
    return dict(time=time.time(),available=memory,rss=rss,ram=used,vm_swap=swapped,
                cgroup=str(cg),swap_max=(cg/'memory.swap.max').read_text().strip(),
                swap_current=int((cg/'memory.swap.current').read_text()),
                memory_max=(cg/'memory.max').read_text().strip(),disk_free=disk.f_bavail*disk.f_frsize)


def guard(s):
    save(ROOT/'resource-current.json',s)
    assert 'user.slice/user-1001.slice/user@1001.service/app.slice/pim-pt5-resume-20261108-r2.service' in s['cgroup'],'wrong service cgroup'
    assert s['available']>=32*GIB and s['rss']+s['ram']<8*GIB and s['ram']<512*1024**2,'resource guard'
    assert s['disk_free']>=32*GIB,'host disk reserve'
    assert s['swap_max']=='0' and s['swap_current']==s['vm_swap']==0,'swap guard'
    alive=ROOT/'collector-alive.json'
    last=read(alive)['time'] if alive.exists() else read(ROOT/'activation-window.json')['started']
    assert time.time()-last<1800,'collector absent for 30 minutes'


def config(settings,mode):
    c=json.loads(json.dumps(settings['config']))
    if mode=='pim_l1':c['pim'].update(pim_perfect_l1=True,tlb_oracle_normal_lookup=True)
    elif mode=='pim_stlb':c['pim'].update(pim_perfect_stlb=True,tlb_oracle_normal_lookup=True)
    elif mode=='pim_pwc':c['pim']['pim_perfect_pwc']=True
    elif mode.startswith('pte_'):c['pim']['pim_pte_cache_hit']=mode[4:]
    elif mode!='baseline':raise ValueError(mode)
    return c


def run(item, deadline, binary_sha):
    folder=ROOT/'runs'/item['label'];folder.mkdir(parents=True,exist_ok=False)
    settings=read(ROOT/(item['job']['model']+'-settings.json'))
    job=dict(item['job'],producer_result=str(folder/'producer.json'))
    save(folder/'job.json',job);save(folder/'config.json',config(settings,item['mode']))
    binary=ROOT/'build-5-link-fix/pim_ooo'
    assert sha(binary)==binary_sha
    fd=os.memfd_create('pt5-oracle');data=binary.read_bytes()
    with os.fdopen(os.dup(fd),'wb') as f:f.write(data)
    os.fchmod(fd,0o700)
    prod=sim=None;pi=si=None;started=time.time()
    result=dict(status='failed',item=item,binary_sha256=binary_sha,started=started)
    try:
        guard(snapshot())
        with (folder/'producer.log').open('wb') as plog,(folder/'sim.log').open('wb') as slog,(folder/'resources.jsonl').open('w') as resource_log:
            prod=subprocess.Popen(['python3','-B',str(ROOT/'stream_native.py'),str(ROOT/(job['model']+'-settings.json')),str(folder/'job.json')],
                 stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=plog,start_new_session=True)
            sim=subprocess.Popen(['taskset','-c','8',f'/proc/self/fd/{fd}',str(folder/'config.json'),str(ROOT/'mmu5.cfg'),'-',str(folder/'output.json')],
                 stdin=prod.stdout,stdout=slog,stderr=slog,start_new_session=True,pass_fds=(fd,))
            prod.stdout.close()
            for _ in range(200):
                pi=identity(prod.pid);si=identity(sim.pid)
                if pi['affinity']==[9] and si['affinity']==[8] and 'taskset' not in si['command']:break
                time.sleep(.01)
            else:raise RuntimeError('stable child identity not obtained')
            save(folder/'launch.json',dict(producer=pi,simulator=si))
            while prod.poll() is None or sim.poll() is None:
                if prod.poll() not in (None,0) or sim.poll() not in (None,0):raise RuntimeError('child nonzero exit')
                s=snapshot();resource_log.write(json.dumps(s)+'\n');resource_log.flush();guard(s)
                if time.time()>min(deadline,started+7200):raise TimeoutError('case/batch deadline')
                time.sleep(5)
            assert sim.wait()==prod.wait()==0
        producer=read(folder/'producer.json');assert producer['status']=='passed'
        paired=ROOT/'pairs'/f'{job["model"]}-{job["unit"]}-w{job["warmup_layers"]}.json'
        baseline=read(paired) if paired.exists() else None
        metrics=validate(read(folder/'output.json'),settings,job,item['mode'],baseline)
        normalized=producer['normalized_plain_sha256']
        if item['mode']=='baseline':
            assert baseline is None
            paired.parent.mkdir(exist_ok=True)
            save(paired,dict(label=item['label'],layout_sha256=metrics['layout_sha256'],cycles=metrics['cycles'],input_sha256=normalized))
        else:
            assert baseline and normalized==baseline['input_sha256'],'paired input bytes changed'
            metrics.update(baseline_cycles=baseline['cycles'],cycle_reduction=1-metrics['cycles']/baseline['cycles'],speedup=baseline['cycles']/metrics['cycles'])
        save(folder/'metrics.json',metrics)
        result.update(status='validated',output_sha256=sha(folder/'output.json'),metrics_sha256=sha(folder/'metrics.json'),producer_sha256=sha(folder/'producer.json'))
    except BaseException as exc:
        result['error']=repr(exc)
        save(folder/'failure-trigger.json',dict(error=repr(exc),producer=pi,simulator=si,time=time.time()))
        for p,i in ((sim,si),(prod,pi)):
            if p is not None and p.poll() is None:
                if i is None:
                    # This unreaped Popen child cannot have a recycled PID.
                    i=identity(p.pid)
                    assert str(ROOT) in i['command'] and i['pgid']==i['sid']==p.pid
                stop(p,i)
    finally:
        os.close(fd)
        result.update(seconds=time.time()-started,producer_rc=None if prod is None else prod.poll(),simulator_rc=None if sim is None else sim.poll())
        save(folder/'result.json',result)
    if result['status']!='validated':raise RuntimeError(result)
    return result
