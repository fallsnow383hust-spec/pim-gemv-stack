"""Interactive entry. Credentials stay exclusively in the user's SSH terminal."""
import json
from pathlib import Path
import subprocess
import sys
import time
ROOT=Path(__file__).resolve().parent
def preflight_imports():
    for rel in ('pt5/collector.py','full/collector_new.py','thirtytwo/send.py'):
        entry=ROOT/rel
        code='import runpy,sys;from pathlib import Path;p=Path(sys.argv[1]);sys.path.insert(0,str(p.parent));runpy.run_path(str(p),run_name="preflight_import_only")'
        result=subprocess.run([sys.executable,'-B','-X','utf8','-c',code,str(entry)],capture_output=True,text=True,encoding='utf8',timeout=60,creationflags=0x08000000)
        if result.returncode:raise RuntimeError('Import preflight failed for '+rel+': '+result.stderr[-3000:])
def main():
    assert time.time()<1794195779.697194,'Original Oracle deadline expired; review scope instead of resetting it.'
    assert json.loads((ROOT/'VALIDATION.json').read_bytes())['definitions_unchanged']
    assert not (ROOT/'owner.once').exists(),'Existing owner attempt; inspect rather than restarting.'
    preflight_imports()
    # A single explicit new entry; do not replace an existing running sender.
    code=r"$ErrorActionPreference='Stop'; @(Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python|ssh' -and $_.CommandLine -match 'four-route-resume-20261108.*(owner|send|collector)\.py' } | Select-Object ProcessId,CommandLine) | ConvertTo-Json -Compress"
    p=subprocess.run(['powershell','-NoProfile','-Command',code],capture_output=True,text=True,check=True,creationflags=0x08000000)
    assert not p.stdout.strip(),'An existing owner/sender/collector needs inspection.'
    # Keep a session open while checking/restoring tmpfs. Do not change logind
    # or enable linger: the experiment owner takes over this bounded session.
    hold_args=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','pim-server',"printf 'READY\\n'; timeout 3600 cat >/dev/null"]
    hold=subprocess.Popen(hold_args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=0x08000000)
    assert hold.stdout.readline().strip()==b'READY'
    subprocess.run([sys.executable,'-B','-X','utf8',str(ROOT/'restore_tmpfs.py')],check=True,creationflags=0x08000000)
    with (ROOT/'owner.stdout.log').open('xb') as out,(ROOT/'owner.stderr.log').open('xb') as err:
        owner=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/'owner.py')],stdout=out,stderr=err,creationflags=0x08000000)
    (ROOT/'owner-launch.json').write_text(json.dumps(dict(pid=owner.pid,time=time.time(),argv=[sys.executable,'-B','-X','utf8',str(ROOT/'owner.py')])),encoding='utf8')
    ready_until=time.time()+45
    while time.time()<ready_until:
        assert owner.poll() is None,'Local owner failed; no remote services will be started. Inspect owner.stderr.log.'
        ready=ROOT/'owner-ready.json'
        if ready.exists() and json.loads(ready.read_bytes())['pid']==owner.pid:break
        time.sleep(.5)
    else:raise TimeoutError('Local collectors not ready; no remote services started')
    print('Four-route continuation: 1 baseline + 45 Oracle + 33 full-model + 168 five-level cases.',flush=True)
    print('Three simulator lanes; retained results excluded; host reserve 32 GiB. Enter server sudo password below.',flush=True)
    args=['ssh','-tt','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','pim-server',
          'python3 -B /home/xfy/projects/pim-gemv-stack-stage512-20260927/four-route-resume-20261108-r2/server_start.py']
    rc=subprocess.run(args).returncode
    hold.stdin.close();hold.wait(timeout=30)
    (ROOT/'authentication-return.json').write_text(json.dumps(dict(time=time.time(),returncode=rc)),encoding='utf8')
    print('Authentication returned. Do not launch a second copy; check OWNER_STATUS.json and service evidence.',flush=True)
if __name__=='__main__':main()
