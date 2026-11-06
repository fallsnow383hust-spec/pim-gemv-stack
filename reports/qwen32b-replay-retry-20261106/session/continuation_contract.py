"""Final one-case run: the only two-hour clock is the actual protected service start."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time

BASE = '/home/xfy/projects/pim-gemv-stack-stage512-20260927/'
OLD = BASE + 'qwen32b-replay-20261104-cont2'
SERVER = BASE + 'qwen32b-replay-retry-20261106-v1'
UNIT = 'pim-qwen32b-retry-20261106.service'
REPORT = 'qwen32b-replay-retry-20261106/session'
PORT = 17740
SPAN = 7200
TARGET = 'head_tail-warm4'
BIN = '081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3'
SETTINGS = 'bd0a252848eb9d8086088c267ee2083d1de4f623537bdc6774657d796b9a2482'
VALIDATOR = '233a12f9b460865460bedc55dffc343b2b0f4642f905ff30e89d76d0d16ba372'
OLD_CONTRACT = '3e3c20de93c88b41e3ea74a7fa96ca2bcb71c4e35abb2aacb6450612b25121fc'
GIB = 1 << 30


def read(f):
    f = Path(f)
    assert f.is_file() and f.stat().st_size < 8 << 20, str(f)
    return json.loads(f.read_text('utf-8-sig'))


def sha(f, limit=8 << 20):
    f = Path(f); assert f.is_file() and f.stat().st_size < limit
    return hashlib.sha256(f.read_bytes()).hexdigest()


def once(f, value):
    with Path(f).open('x', encoding='utf-8') as h:
        json.dump(value, h, ensure_ascii=False, indent=2); h.write('\n')


def unit_state(unit):
    fields = ['LoadState','ActiveState','SubState','MainPID','InvocationID','ControlGroup',
              'User','LimitAS','ExecMainStartTimestampMonotonic','RuntimeMaxUSec']
    p = subprocess.run(['systemctl','show',unit] + sum((['-p',x] for x in fields),[]),
                       capture_output=True,text=True,timeout=10)
    return dict(x.split('=',1) for x in p.stdout.splitlines() if '=' in x)


def _prior_history():
    """All clocks here validate historical termination receipts, not a new experiment."""
    old = Path(OLD) if os.name != 'nt' else Path('C:/pim_gemv/reports/qwen32b-replay-finalcase-20261104')
    f = old/'continuation_contract.py'; assert sha(f)==OLD_CONTRACT
    spec = importlib.util.spec_from_file_location('frozen_predecessor',f)
    legacy = importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
    chosen={}; walkers={}
    for key in ('original','continuation'):
        audit=legacy.prior(key);audit['PORT']=PORT
        s=audit['server_snapshot']()
        # The predecessor admission helper also checked its own run window. We
        # use it only to verify immutable, historical deadline and exit evidence.
        # This transient observation validity bound never enters any run timer.
        audit['END']=s['at']+60
        chosen[key]=audit['select_remaining'](s)
        assert s['settings_sha256']==SETTINGS and s['validator_sha256']==VALIDATOR
        assert s['build']['experiment']==BIN
        for j in s['jobs']:
            f=Path(audit['OLD_ROOT'])/'runs'/j['name']/'walk-events.bin'
            if f.exists():walkers[str(f)]=f.stat().st_size
    a,b=chosen['original'],chosen['continuation']
    assert len(a['completed'])==9 and len(b['completed'])==4
    completed=a['completed']+b['completed']
    assert len(set(completed))==13 and TARGET not in completed
    assert [j['name'] for j in b['remaining']]==[TARGET]
    assert b['remaining']==read(old/'jobs.json')
    old_state=unit_state('pim-qwen32b-replay-cont2-20261104.service')
    assert old_state['ActiveState']=='inactive' and old_state['MainPID']=='0'
    assert not any((old/n).exists() for n in ['controller.once','listener.json','failure.json','runs','guard-failure.json','result.json'])
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            args=(proc/'cmdline').read_bytes().split(b'\0')
            cg=(proc/'cgroup').read_text()
            assert not any(a.startswith((OLD+'/').encode()) for a in args) and '/system.slice/pim-qwen32b-replay-cont2-20261104.service' not in cg, 'prior process still live'
        except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    for proto in ('tcp','tcp6'):
        for line in Path('/proc/net',proto).read_text().splitlines()[1:]:
            cols=line.split()
            assert not (cols[3]=='0A' and int(cols[1].split(':')[1],16) in (17738,PORT)), 'port occupied'
    available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
    v=os.statvfs(old); free=v.f_frsize*v.f_bavail
    assert min(available,free)>=32*GIB
    return dict(completed=completed,remaining=b['remaining'],old_walkers=walkers,available=available,disk_free=free)


def manifest(root):
    root=Path(root);m=read(root/'continuation.json')
    assert m['server_root']==SERVER and m['unit']==UNIT and m['span_seconds']==SPAN
    assert m['authorization']=='继续跑（2026-11-06）；认证后最多2小时' and m['deadline_anchor']=='actual_protected_service_start'
    assert len(set(m['completed']))==13 and TARGET not in m['completed']
    assert small_job(root,m) and sha(root/'settings.json')==m['settings_sha256']==SETTINGS
    for f,d in m['runtime_sha256'].items():assert sha(root/f)==d, f
    return m


def small_job(root,m):
    j=read(root/'jobs.json')
    return j==m['remaining'] and [x['name'] for x in j]==[TARGET] and sha(root/'jobs.json')==m['jobs_sha256']


def server_admit(root):
    root=Path(root);assert str(root)==SERVER
    for f in ('controller.once','activation-window.json','failure.json','guard-failure.json','result.json','runs'):
        assert not (root/f).exists(), 'new run already attempted: '+f
    m=manifest(root);s=history()
    assert s['completed']==m['completed'] and s['remaining']==m['remaining']
    assert sha(root/'validate_case.py')==VALIDATOR
    assert sha(root/'gate-verification.json')==m['gate_sha256']
    assert read(root/'gate-verification.json')['status']=='passed'


def window_from_start(start_usec,mono_now,wall_now):
    start=start_usec/1e6
    assert 0<start<=mono_now and mono_now-start<SPAN, 'invalid or exhausted service clock'
    return dict(start_utc=wall_now-(mono_now-start), deadline_utc=wall_now-(mono_now-start)+SPAN,
                start_monotonic_us=start_usec, deadline_monotonic=start+SPAN, span_seconds=SPAN)


def activate(root):
    """Called only by the controller inside the new system unit, after sudo."""
    root=Path(root);u=unit_state(UNIT)
    assert int(u['MainPID'])==os.getpid() and u['User']=='xfy' and len(u['InvocationID'])==32
    assert u['ControlGroup']=='/system.slice/'+UNIT and int(u['LimitAS'])==128*GIB
    assert u['RuntimeMaxUSec'] in ('2h','7200s','2h 0min')
    assert Path('/proc/self/cgroup').read_text().strip()=='0::/system.slice/'+UNIT
    assert sorted(os.sched_getaffinity(0))==[2]
    server_admit(root)
    window=window_from_start(int(u['ExecMainStartTimestampMonotonic']),time.monotonic(),time.time())
    window.update(unit=UNIT,invocation_id=u['InvocationID'],main_pid=os.getpid(),status='active',anchor='ExecMainStartTimestampMonotonic')
    once(root/'activation-window.json',window)
    return window


def verified_live(root):
    root=Path(root)
    for f in ('failure.json','guard-failure.json'):
        if (root/f).exists(): return {'status':'failed','fault':f}
    if not (root/'listener.json').exists():return {'status':'waiting'}
    u=unit_state(UNIT);w=read(root/'activation-window.json');l=read(root/'listener.json');pid=int(u['MainPID'])
    assert u['ActiveState']=='active' and u['InvocationID']==w['invocation_id'] and pid==w['main_pid']==l['controller']['pid']
    assert int(u['ExecMainStartTimestampMonotonic'])==w['start_monotonic_us']
    assert w['span_seconds']==SPAN and abs(w['deadline_utc']-w['start_utc']-SPAN)<1e-6
    assert time.monotonic()<w['deadline_monotonic'] and l['deadline']==w['deadline_utc'] and l['port']==PORT
    proc=Path('/proc',str(pid)); st=(proc/'stat').read_text().rsplit(')',1)[1].split();cg=(proc/'cgroup').read_text()
    cmd=[a.decode() for a in (proc/'cmdline').read_bytes().split(b'\0') if a]
    assert cmd==['/usr/bin/python3','-B',str(root/'controller.py')]
    assert int(st[19])==l['controller']['start_ticks'] and os.getpgid(pid)==l['controller']['pgid'] and os.getsid(pid)==l['controller']['sid']
    assert cg.strip()=='0::/system.slice/'+UNIT and sorted(os.sched_getaffinity(pid))==[2]
    cgdir=Path('/sys/fs/cgroup/system.slice')/UNIT
    limits={f:(cgdir/f).read_text().strip() for f in ['memory.high','memory.max','memory.swap.max','memory.swap.current']}
    assert limits=={'memory.high':'max','memory.max':'max','memory.swap.max':'0','memory.swap.current':'0'}
    return dict(status='verified',unit=u,window=w,listener=l,actual=dict(command=cmd,start_ticks=int(st[19]),pgid=os.getpgid(pid),sid=os.getsid(pid),cgroup=cg,affinity=[2]),limits=limits,observed_utc=time.time())


def sender_deadline(folder):
    folder=Path(folder);m=manifest(folder);s=read(folder/'handshake-verified.json');w=s['window']
    assert s['status']=='verified' and s['unit']['InvocationID']==w['invocation_id']
    assert w['unit']==UNIT and w['span_seconds']==SPAN and abs(w['deadline_utc']-w['start_utc']-SPAN)<1e-6
    assert w['start_utc']-2<=time.time()<w['deadline_utc']
    assert [j['name'] for j in m['remaining']]==[TARGET]
    for f in ('sender.once','sender-failure.json','result.json'):
        assert not (folder/f).exists(),'sender already attempted: '+f
    return w['deadline_utc']


def previous_failed_attempt():
    prior=Path(BASE+'qwen32b-replay-final-20261105-v1')
    unit='pim-qwen32b-final-20261105.service'
    u=unit_state(unit)
    assert u['ActiveState']=='inactive' and u['MainPID']=='0'
    cg=Path('/sys/fs/cgroup/system.slice')/unit
    assert not cg.exists() or not (cg/'cgroup.procs').read_text().strip()
    w=read(prior/'activation-window.json')
    assert w['invocation_id']=='e74cdb9b46bc4733a8d534cba599e8e9'
    r=read(prior/'runs/head_tail-warm4/result.json')
    assert r['status']=='failed' and r['simulator_returncode']==-15
    assert (prior/'guard-failure.json').is_file() and (prior/'controller.once').is_file()
    assert not (prior/'runs/head_tail-warm4/output.json').exists()
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            args=(proc/'cmdline').read_bytes().split(b'\0')
            cgroup=(proc/'cgroup').read_text()
            assert not any(a.startswith((str(prior)+'/').encode()) for a in args)
            assert '/system.slice/'+unit not in cgroup
        except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    for proto in ('tcp','tcp6'):
        for line in Path('/proc/net',proto).read_text().splitlines()[1:]:
            cols=line.split()
            assert not (cols[3]=='0A' and int(cols[1].split(':')[1],16) in (17739,PORT))
    f=prior/'runs/head_tail-warm4/walk-events.bin'
    return dict(unit=u,window=w,result=r,walker_bytes=f.stat().st_size if f.exists() else 0)


def headroom_samples(root):
    rows=[]
    for i in range(3):
        if i:time.sleep(10)
        available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
        v=os.statvfs(root)
        rows.append(dict(utc=time.time(),mono=time.monotonic(),available=available,disk_free=v.f_frsize*v.f_bavail))
    ok=all(r['available']>=50*GIB and r['disk_free']>=32*GIB for r in rows)
    once(Path(root)/'authenticated-headroom.json',dict(passed=ok,samples=rows,start_floor_GiB=50,runtime_floor_GiB=32))
    assert ok,'insufficient headroom after authentication; no service started'


def history():
    evidence=previous_failed_attempt()
    s=_prior_history()
    assert evidence['walker_bytes']==0, 'unbudgeted previous walker; inspect without replaying'
    assert s['available']>=50*GIB, 'need 50 GiB available for this admission'
    s['previous_failed_attempt']=evidence
    return s
