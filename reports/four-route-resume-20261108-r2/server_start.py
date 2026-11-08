"""One personal authentication; launch only the reviewed isolated continuations."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parent
GIB=1<<30
PATHS={'pt5':Path('/dev/shm/pim-pt5-resume-20261108-r2'),
       'thirtytwo':ROOT/'thirtytwo','full':Path('/dev/shm/pim-full-resume-20261108-r2')}
UNITS={'pt5':'pim-pt5-resume-20261108-r2.service','thirtytwo':'pim-qwen32b-resume-20261108-r2.service','full':'pim-full-resume-20261108-r2.service'}

def read(p):return json.loads(p.read_bytes())
def save(p,v):
    q=p.with_suffix('.writing');q.write_text(json.dumps(v));q.replace(p)
def unit(name):
    p=subprocess.run(['systemctl',*(['--user'] if name in UNITS.values() else []),'show',name,'-p','MainPID','-p','ActiveState','-p','ControlGroup','-p','InvocationID'],capture_output=True,text=True,check=True)
    return dict(x.split('=',1) for x in p.stdout.splitlines() if '=' in x)
def verify():
    for prior in ['pim-qwen32b-replay-20261104.service','pim-qwen32b-replay-cont1-20261104.service',
                  'pim-qwen32b-replay-cont2-20261104.service','pim-qwen32b-final-20261105.service',
                  'pim-qwen32b-oracle-20261107.service','pim-qwen32b-retry-20261106.service','pim-pt5-oracle-20261107.service',
                  'pim-pt5-resume-20261108.service','pim-qwen32b-resume-20261108.service','pim-full-resume-20261108.service']:
        old=unit(prior);assert old['MainPID']=='0' and old['ActiveState'] in ('inactive','failed'),prior
    for name,folder in PATHS.items():
        assert folder.is_dir()
        assert unit(UNITS[name])['MainPID']=='0'
        for marker in ('controller.once','attempt.once','activation-window.json','controller-launch.json'):
            assert not (folder/marker).exists(),(name,marker)
        m=read(folder/('runtime-manifest.json' if name=='pt5' else 'manifest.json'))
        assert all(hashlib.sha256((folder/n).read_bytes()).hexdigest()==h for n,h in m['files'].items()),name
    assert read(PATHS['pt5']/'build-complete.json')['status']=='built_layout_and_four_level_regression_passed_trace_equivalence_passed'
    assert time.time()<1794195779.697194 and time.time()<1794291038.9971867
    assert not (ROOT/'start.once').exists()
def headroom():
    rows=[]
    for i in range(3):
        if i:time.sleep(10)
        avail=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
        disk=os.statvfs(ROOT)
        rows.append(dict(time=time.time(),available=avail,disk_free=disk.f_bavail*disk.f_frsize))
    save(ROOT/'authenticated-headroom.json',rows)
    assert all(r['available']>=50*GIB and r['disk_free']>=32*GIB for r in rows)
def start(name):
    folder=PATHS[name];cap={'pt5':8*GIB,'full':24000*1024**2,'thirtytwo':'infinity'}[name]
    cpus={'pt5':'8 9','full':'10 11','thirtytwo':'2 6'}[name]
    span={'pt5':int(1794291038.9971867-time.time()),'thirtytwo':48*3600,'full':72*3600}[name]
    aslimit=128*GIB if name=='thirtytwo' else 12*GIB
    if name=='full':
        plan=read(folder/'manifest.json');now=time.time()
        plan['deadline_utc']=now+72*3600;plan['recovery']['first_started_utc']=now
        save(folder/'manifest.json',plan)
        save(folder/'activation-window.json',dict(started=now,deadline=now+72*3600,prior_window_unchanged=True))
    cmd=['systemd-run','--user','--unit='+UNITS[name],'--collect','--uid=xfy',
         '-p','WorkingDirectory='+str(folder),'-p','MemoryAccounting=yes','-p','MemoryHigh=infinity',
         '-p','MemoryMax='+str(cap),'-p','MemorySwapMax=0','-p','LimitAS='+str(aslimit),'-p','LimitCORE=0',
         '-p','CPUAffinity='+cpus,'-p','KillMode=control-group','-p','NoNewPrivileges=yes','-p','RuntimeMaxSec='+str(span),
         '/usr/bin/python3','-B',str(folder/('run.py' if name=='full' else 'controller.py'))]
    subprocess.run(cmd,check=True)
    for attempt in range(30):
        current=unit(UNITS[name]);pid=int(current['MainPID'])
        if pid:
            proc=Path('/proc',str(pid))
            try:
                fields=(proc/'stat').read_text().rsplit(')',1)[1].split()
                command=(proc/'cmdline').read_bytes().replace(bytes([0]),b' ').decode()
                if str(folder/('run.py' if name=='full' else 'controller.py')) in command:
                    cg=Path('/sys/fs/cgroup'+current['ControlGroup'])
                    identity=dict(pid=pid,start_ticks=int(fields[19]),pgid=os.getpgid(pid),sid=os.getsid(pid),command=command,
                                  affinity=sorted(os.sched_getaffinity(pid)),cgroup=(proc/'cgroup').read_text(),limits=(proc/'limits').read_text(),
                                  memory={n:(cg/n).read_text().strip() for n in ['memory.max','memory.swap.max','memory.swap.current']})
                    assert current['ControlGroup']=='/user.slice/user-1001.slice/user@1001.service/app.slice/'+UNITS[name]
                    assert identity['memory']['memory.swap.max']=='0' and identity['memory']['memory.swap.current']=='0'
                    break
            except (FileNotFoundError,ProcessLookupError):pass
        time.sleep(.1)
    else:raise RuntimeError((name,'controller identity not verified'))
    save(ROOT/(name+'-start.json'),dict(time=time.time(),argv=cmd,unit=current,identity=identity))
def wait_for(name,relative,timeout):
    until=time.time()+timeout;folder=PATHS[name]
    while time.time()<until:
        assert not (folder/'failure.json').exists(),(name,'failure retained')
        if (folder/relative).exists():return
        assert unit(UNITS[name])['ActiveState']=='active',(name,'service exited')
        time.sleep(2)
    raise TimeoutError((name,relative))
def main():
    verify()
    headroom();verify()
    with (ROOT/'start.once').open('x') as f:f.write(str(time.time()))
    start('pt5')
    wait_for('pt5','admission.json',120)
    # A passed admission alone precedes its assertion by a few instructions.
    while read(PATHS['pt5']/'state.json')['status']=='waiting_for_32b_exit':
        assert unit(UNITS['pt5'])['ActiveState']=='active';time.sleep(1)
    assert all(s['available']>=50*GIB for s in read(PATHS['pt5']/'admission.json'))
    start('thirtytwo')
    wait_for('thirtytwo','listener.json',1800)
    wait_for('thirtytwo','runs/head_tail-warm4/launch.json',600)
    start('full')
    save(ROOT/'launch-complete.json',dict(time=time.time(),units={n:unit(u) for n,u in UNITS.items()}))
    print('Three protected services dispatched. Four routes retained separately. See local checkpoint.',flush=True)

if __name__=='__main__':
    try:main()
    except BaseException as exc:
        save(ROOT/'launch-failure.json',dict(time=time.time(),error=repr(exc)))
        raise
