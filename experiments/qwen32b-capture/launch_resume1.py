"""Operator entry: existing partial only. Never run this script itself as root."""
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from model_resume1 import BASE, END, UNIT, preflight, read


def launch(start=False):
    assert os.getuid()==os.geteuid()==1001 and BASE==Path(__file__).resolve().parent
    for n,h in read(BASE,'resume1-sources.json').items():
        assert Path(n).name==n and hashlib.sha256((BASE/n).read_bytes()).hexdigest()==h,n
    result=preflight(BASE)
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            if p.stat().st_uid!=1001:continue
            args=(p/'cmdline').read_bytes().split(b'\0')
        except (FileNotFoundError,ProcessLookupError):continue
        for n in ('model_controller.py','model_controller_resume1.py','fifo_upload_bridge.py','fifo_upload_bridge_resume1.py'):
            assert os.fsencode(BASE/n) not in args,('existing model transfer process',p.name)
    info=subprocess.run(['systemctl','show',UNIT,'-p','LoadState','--value'],capture_output=True,text=True,timeout=8)
    assert info.stdout.strip()=='not-found',('existing system unit',info.stdout,info.stderr)
    seconds=int(datetime.fromisoformat(END).timestamp()-time.time())
    assert seconds>0
    argv=['/usr/bin/systemd-run','--system','--unit='+UNIT,'--collect','--service-type=exec',
          '--uid=1001','--gid=1001','-p','NoNewPrivileges=yes','-p','MemoryAccounting=yes',
          '-p','MemoryHigh=6G','-p','MemoryMax=7G','-p','MemorySwapMax=0','-p','CPUAffinity=2',
          '-p','LimitAS=137438953472','-p','LimitCORE=0','-p','TasksMax=64','-p','KillMode=control-group',
          '-p','TimeoutStopSec=10','-p','OOMPolicy=kill','-p','Restart=no','-p','RuntimeMaxSec='+str(seconds),
          '-p','WorkingDirectory='+str(BASE),'/usr/bin/python3','-B',str(BASE/'model_controller_resume1.py')]
    result.update(unit=UNIT,user=1001,command=argv,checked_at=time.time())
    if not start:return result
    print('Starting one protected system service as xfy. No other services will change.',flush=True)
    code=subprocess.run(['/usr/bin/sudo','--',*argv]).returncode
    result.update(returncode=code,ended=time.time())
    with (BASE/('resume1-system-launch-'+str(time.time_ns())+'.json')).open('x') as f:json.dump(result,f,indent=2)
    if code:raise SystemExit(code)
    return result


if __name__=='__main__':
    assert sys.argv[1:] in (['--check'],['--start'])
    print(json.dumps(launch(sys.argv[1]=='--start')))
