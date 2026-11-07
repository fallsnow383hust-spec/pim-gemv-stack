"""Personally authenticated, bounded system.slice service; no credentials stored."""
import hashlib
import json
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parent
UNIT='pim-pt5-oracle-20261107.service'


def main():
    assert str(ROOT)=='/dev/shm/pim-pt5-oracle-20261107-v1'
    manifest=json.loads((ROOT/'runtime-manifest.json').read_bytes())
    for name,value in manifest['files'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==value,name
    assert json.loads((ROOT/'build-complete.json').read_bytes())['status'].endswith('trace_equivalence_passed')
    assert not any((ROOT/n).exists() for n in ('start.once','controller.once','activation-window.json'))
    state=subprocess.run(['systemctl','show',UNIT,'--property=LoadState','--value'],capture_output=True,text=True)
    assert state.stdout.strip()=='not-found'
    subprocess.run(['sudo','-v'],check=True)
    with (ROOT/'start.once').open('x') as f:f.write(str(time.time()))
    subprocess.run(['sudo','-n','systemd-run','--unit='+UNIT,'--collect','--uid=xfy',
       '--property=WorkingDirectory='+str(ROOT),'--property=MemoryAccounting=yes',
       '--property=MemoryMax=8589934592','--property=MemorySwapMax=0',
       '--property=LimitAS=12884901888','--property=LimitCORE=0','--property=CPUAffinity=8 9',
       '--property=KillMode=control-group','--property=RuntimeMaxSec=259200',
       '--property=NoNewPrivileges=yes','/usr/bin/python3','-B',str(ROOT/'controller.py')],check=True)


if __name__=='__main__':main()
