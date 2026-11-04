"""Authorized system service; requires existing interactive sudo authentication."""
import json,os,pathlib,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parent
END=1793805960
UNIT='pim-qwen32b-replay-cont2-20261104.service'
def main():
    from continuation_contract import server_admit
    server_admit(ROOT)
    assert time.time()<END and not (ROOT/'controller.once').exists()
    assert json.loads((ROOT/'gate-verification.json').read_text())['status']=='passed'
    unit=subprocess.run(['systemctl','show',UNIT,'-p','LoadState','-p','ActiveState','-p','MainPID'],text=True,capture_output=True)
    assert 'LoadState=not-found' in unit.stdout,unit.stdout
    command=['sudo']+(['-n'] if '--noninteractive' in sys.argv else [])+['systemd-run','--unit='+UNIT,'--collect','--uid=xfy',
        '--property=WorkingDirectory='+str(ROOT),'--property=MemoryAccounting=yes','--property=MemoryHigh=infinity',
        '--property=MemoryMax=infinity','--property=MemorySwapMax=0','--property=LimitAS=137438953472',
        '--property=LimitCORE=0','--property=CPUAffinity=2 6','--property=KillMode=control-group',
        '--property=RuntimeMaxSec='+str(int(END-time.time())),'--property=NoNewPrivileges=yes',
        '/usr/bin/python3','-B',str(ROOT/'controller.py')]
    result=subprocess.run(command)
    raise SystemExit(result.returncode)
if __name__=='__main__':main()
