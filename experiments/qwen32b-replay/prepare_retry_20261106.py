"""One explicitly authorized retry after the diagnosed November 5 host-memory stop.

Preserve the frozen replay, namespace the new attempt, and check headroom before
deployment and again after personal authentication. Never retries a failed run.
"""
import json
import sys
from pathlib import Path

import prepare_activated as p
import finalcase_headroom as h

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / 'reports/qwen32b-replay-retry-20261106'
PRIOR = ROOT / 'reports/qwen32b-replay-final-20261105'
SERVER = p.c.BASE + 'qwen32b-replay-retry-20261106-v1'
UNIT = 'pim-qwen32b-retry-20261106.service'
ORIGINAL_RENDER = p.render
p.c.SERVER = SERVER
p.c.UNIT = UNIT
p.c.REPORT = 'qwen32b-replay-retry-20261106/session'
p.c.PORT = 17740
p.OUT = ROOT / 'reports' / p.c.REPORT

EXTRA = r'''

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
'''


def render():
    files = ORIGINAL_RENDER()
    files['send.py'] = p.exact(files['send.py'].decode(),
        'ROOT=Path(__file__).resolve().parents[2]',
        'ROOT=Path(__file__).resolve().parents[3]').encode()
    contract = files['continuation_contract.py'].decode()
    contract = contract.replace('qwen32b-replay-final-20261105-v1', 'qwen32b-replay-retry-20261106-v1')
    contract = contract.replace('pim-qwen32b-final-20261105.service', UNIT)
    contract = contract.replace("REPORT = 'qwen32b-replay-final-20261105'", "REPORT = '" + p.c.REPORT + "'")
    contract = contract.replace('PORT = 17739', 'PORT = 17740')
    contract = p.exact(contract, 'def history():', 'def _prior_history():')
    contract = contract.replace("m['authorization']=='现在安排，认证后计时'", "m['authorization']=='继续跑（2026-11-06）；认证后最多2小时'")
    files['continuation_contract.py'] = (contract + EXTRA).encode()
    entry = files['auth_entry.py'].decode().replace('1773[6789]', '(?:1773[6789]|17740)')
    files['auth_entry.py'] = entry.encode()
    service = files['start_service.py'].decode()
    service = p.exact(service, '    from continuation_contract import server_admit',
                     '    from continuation_contract import server_admit,headroom_samples')
    service = p.exact(service, '    command=[\'sudo\']',
                     "    auth=['sudo']+(['-n'] if '--noninteractive' in sys.argv else [])+['-v']\n"
                     "    subprocess.run(auth,check=True)\n"
                     "    headroom_samples(ROOT)\n    server_admit(ROOT)\n"
                     "    command=['sudo']")
    files['start_service.py'] = service.encode()
    for name, data in files.items():compile(data,name,'exec')
    return files


def check():
    files=render()
    prior=PRIOR
    for name, start, end in [('controller.py','def run_job','def main()'),
                             ('send.py','def check_parts','def main()')]:
        old=(prior/name).read_text('utf-8')
        new=files[name].decode().replace('17740','17739')
        assert old[old.index(start):old.index(end)]==new[new.index(start):new.index(end)]
    assert p.c.SPAN==7200
    assert b"'--property=RuntimeMaxSec='+str(SPAN)" in files['start_service.py']
    assert b'available<32*GIB' in files['controller.py']
    assert b'MemoryMax=infinity' in files['start_service.py']
    assert b'r[\'available\']>=50*GIB' in files['continuation_contract.py']
    assert b'(?:1773[6789]|17740)' in files['auth_entry.py']
    assert (p.OUT/'send.py').resolve().parents[3]==ROOT
    # Import only the preamble: this opens no input and cannot call main().
    scope_import={'__file__':str(p.OUT/'send.py'),'__name__':'sender_import_check'}
    preamble=files['send.py'].decode().split('END=0.0',1)[0]
    exec(compile(preamble,'sender_import_check','exec'),scope_import)
    assert scope_import['ROOT']==ROOT and scope_import['OUT']==p.OUT
    assert scope_import['Normalizer'].__module__=='stream_native'
    assert scope_import['ChunkReader'].__module__=='receive_stream'
    # Check the actual prior small receipt, plus the new post-authentication
    # admission at its exact boundaries, without sleeps, SSH, or a service.
    previous=p.c.read(PRIOR/'failure-evidence/runs/head_tail-warm4/result.json')
    assert previous['status']=='failed' and previous['simulator_returncode']==-15
    import types
    scope={'__name__':'offline_check'}
    exec(compile(files['continuation_contract.py'],'contract','exec'),scope)
    for values, disk, expected in [([50*h.GIB]*3,32*h.GIB,True),
                                  ([50*h.GIB,50*h.GIB-1024,50*h.GIB],32*h.GIB,False),
                                  ([50*h.GIB]*3,32*h.GIB-1,False)]:
        it=iter(values);sleeps=[];receipts=[]
        class FakePath:
            def __init__(self,*args):pass
            def __truediv__(self,other):return self
            def read_text(self):return 'MemAvailable: '+str(next(it)//1024)+' kB'
        scope['Path']=FakePath
        scope['time']=types.SimpleNamespace(sleep=sleeps.append,time=lambda:100,monotonic=lambda:100)
        scope['os']=types.SimpleNamespace(statvfs=lambda _:types.SimpleNamespace(f_frsize=1,f_bavail=disk))
        scope['once']=lambda _,value:receipts.append(value)
        try:scope['headroom_samples']('offline')
        except AssertionError:assert not expected
        else:assert expected
        assert sleeps==[10,10] and receipts[0]['passed']==expected
    print('PASS: frozen replay/feed unchanged; 2h service anchor, no task RAM cap, 32GiB runtime floor, 50GiB admission')


def preflight():
    peaks=h.historical_peaks()
    samples=h.observe()
    ready=all(r['available']>=50*h.GIB and r['disk_free']>=32*h.GIB for r in samples)
    result=dict(status='ready' if ready else 'waiting_headroom',samples=samples,
                historical_peak=max(v['rss_bytes'] for v in peaks.values()),
                startup_floor_bytes=50*h.GIB,runtime_floor_bytes=32*h.GIB,
                clock_started=False,case='head_tail-warm4',scope='read-only')
    name='readiness-'+str(int(samples[-1]['utc']))+'.json'
    REPORT.mkdir(exist_ok=True)
    p.c.once(REPORT/name,result)
    print(json.dumps(dict(receipt=name,**result)))
    return ready


def main():
    import os,ctypes
    if os.name=='nt':
        k=ctypes.windll.kernel32
        k.GetCurrentProcess.restype=ctypes.c_void_p
        k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
        assert k.SetProcessAffinityMask(k.GetCurrentProcess(),1<<2)
    if sys.argv[1:]==['--check']:return check()
    if sys.argv[1:]==['--observe']:return preflight()
    assert sys.argv[1:]==['--prepare']
    check()
    assert preflight(),'headroom not ready; no deployment or service started'
    # Keep the prior implementation readable and preserve its exact create-once,
    # budget and independent two-end SHA checks; change only authorization text.
    p.render=render
    source=Path(p.__file__).read_text('utf-8')
    body=source[source.index('def prepare():'):source.index("if __name__=='__main__':")]
    body=p.exact(body,"authorization='现在安排，认证后计时'", "authorization='继续跑（2026-11-06）；认证后最多2小时'")
    exec(compile(body,__file__,'exec'),p.__dict__)
    p.prepare()


if __name__=='__main__':main()
