"""Visible personal sudo entry, then exact service verification and one collector."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from collector import SSH,SERVER,remote,save,HIDDEN

ROOT=Path(__file__).resolve().parent


def main():
    with (ROOT/'auth-entry.once').open('x') as f:f.write(str(time.time()))
    print('Five-level page tables: 1.7B/7B selected ROIs, six Oracles, 168 cases.',flush=True)
    print('CROSS MSHRs; wait for the active 32B queue to exit; bounded 72h service.',flush=True)
    print('Enter server sudo password in this window only. No password is recorded.',flush=True)
    command=list(SSH);command[1]='-tt'
    rc=subprocess.run(command+['python3 -B '+SERVER+'/start_service.py']).returncode
    save(ROOT/'authentication-return.json',dict(time=time.time(),ssh_returncode=rc))
    # Never rerun authentication/start if transport failed after activation.
    end=time.time()+120
    while time.time()<end:
        receipt=remote("""import pathlib,json,subprocess,os
r=pathlib.Path(%r)
p=subprocess.run(['systemctl','show','pim-pt5-oracle-20261107.service','--property=ActiveState,MainPID,InvocationID,ControlGroup,User,LimitAS'],capture_output=True,text=True)
u=dict(s.split('=',1) for s in p.stdout.splitlines() if '=' in s)
w=json.loads((r/'activation-window.json').read_text()) if (r/'activation-window.json').exists() else None
if w:
 pid=int(u['MainPID']);q=pathlib.Path('/proc')/str(pid);s=(q/'stat').read_text().rsplit(')',1)[1].split()
 assert u['ActiveState']=='active' and u['User']=='xfy' and u['ControlGroup']=='/system.slice/pim-pt5-oracle-20261107.service'
 assert int(u['LimitAS'])==12*1024**3
 assert u['InvocationID']==w['invocation_id']
 assert pid==w['identity']['pid'] and int(s[19])==w['identity']['start_ticks']
 assert os.getpgid(pid)==w['identity']['pgid'] and os.getsid(pid)==w['identity']['sid']
 assert (q/'cmdline').read_bytes().split(bytes([0]))[:-1]==[b'/usr/bin/python3',b'-B',str(r/'controller.py').encode()]
 assert sorted(os.sched_getaffinity(pid))==[9]
 cg=pathlib.Path('/sys/fs/cgroup')/u['ControlGroup'].lstrip('/')
 limits={n:(cg/n).read_text().strip() for n in ['memory.max','memory.swap.max','memory.swap.current']}
 assert limits=={'memory.max':'8589934592','memory.swap.max':'0','memory.swap.current':'0'}
 print(json.dumps(dict(window=w,unit=u,limits=limits)))
else:print(json.dumps(None))
"""%SERVER)
        if receipt:break
        time.sleep(5)
    else:raise TimeoutError('service activation not verified; no restart attempted')
    save(ROOT/'handshake-verified.json',receipt)
    assert not (ROOT/'collector.once').exists()
    with (ROOT/'owner.stdout.log').open('xb') as out,(ROOT/'owner.stderr.log').open('xb') as err:
        p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/'owner.py')],stdout=out,stderr=err,creationflags=HIDDEN)
    save(ROOT/'owner-launch.json',dict(pid=p.pid,argv=[sys.executable,'-B','-X','utf8',str(ROOT/'owner.py')],time=time.time()))
    print('Protected service verified; collector started. Formal cases wait for 32B exit.',flush=True)


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        save(ROOT/'auth-failure.json',dict(time=time.time(),error=repr(exc)))
        print('FAILED: '+repr(exc),flush=True)
        raise
