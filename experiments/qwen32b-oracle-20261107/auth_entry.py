"""User authentication entry, then verify the protected service before dispatch."""
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
from common import *

ROOT=Path(__file__).resolve().parent


def windows_rows():
    ps=r'''$ErrorActionPreference='Stop'; $rows=@(Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^(python|pythonw|ssh)\.exe$' -and
    ($_.CommandLine -match 'qwen32b-(replay|oracle)[^ ]*[/\\](send|wait_service|audit_completed|auth_entry)\.py|127\.0\.0\.1:177(3[6789]|4[01])|qwen32b-[^ ]+/start_service\.py')
    } | ForEach-Object {$p=Get-Process -Id $_.ProcessId -ErrorAction Stop
    [ordered]@{pid=$_.ProcessId;command=$_.CommandLine;parent=$_.ParentProcessId;
    creation_ticks=$_.CreationDate.ToUniversalTime().Ticks.ToString();start_ticks=$p.StartTime.ToUniversalTime().Ticks.ToString();affinity=$p.ProcessorAffinity.ToInt64()}})
    ConvertTo-Json -InputObject $rows -Depth 5 -Compress'''
    return json.loads(subprocess.check_output(['powershell','-NoProfile','-Command',ps],text=True,creationflags=HIDDEN))


def observe():
    return remote("""import json,os,sys
from pathlib import Path
root=Path(%r);sys.path.insert(0,str(root));from controller import unit;from common import verify_manifest,read,UNIT,GIB
u=unit()
if (root/'failure.json').exists():
 print(json.dumps({'status':'failed','failure':read(root/'failure.json')}));sys.exit(0)
if not (root/'listener.json').exists():
 print(json.dumps({'status':'waiting','unit':u}));sys.exit(0)
verify_manifest(root)
w=read(root/'activation-window.json');p=int(u['MainPID']);old=w['controller']
assert u['ActiveState']=='active' and p==old['pid'] and u['InvocationID']==w['invocation'] and u['User']=='xfy'
assert int(u['LimitAS'])==128*GIB and u['ControlGroup']=='/system.slice/'+UNIT
proc=Path('/proc',str(p));stat=(proc/'stat').read_text().rsplit(')',1)[1].split()
assert int(stat[19])==old['start_ticks'] and os.getpgid(p)==old['pgid'] and os.getsid(p)==old['sid']
assert (proc/'cmdline').read_bytes().split(bytes([0]))[:-1]==[b'/usr/bin/python3',b'-B',str(root/'controller.py').encode()]
assert (proc/'cgroup').read_text().strip()=='0::/system.slice/'+UNIT and sorted(os.sched_getaffinity(p))==[2]
cg=Path('/sys/fs/cgroup/system.slice')/UNIT;limits={n:(cg/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max','memory.swap.current']}
assert limits=={'memory.high':'max','memory.max':'max','memory.swap.max':'0','memory.swap.current':'0'}
print(json.dumps({'status':'verified','window':w,'unit':u,'limits':limits,'gates':read(root/'gates-verified.json')}))
"""%SERVER)


def main():
    pin();verify_manifest(ROOT)
    assert not [r for r in windows_rows() if r['pid']!=os.getpid()]
    with (ROOT/'auth-entry.once').open('x') as f:f.write(str(time.time()))
    print('32B: six Oracle variants, 66 new cases, sequential. Enter server sudo password.',flush=True)
    print('Same 64GiB layout; host reserve 32GiB. Batch hard cap 48h; case compute cap 2h.',flush=True)
    cmd=list(SSH);cmd[1]='-tt'
    rc=subprocess.run(cmd+['pim-server','python3 -B '+SERVER+'/start_service.py']).returncode
    save(ROOT/'authentication-return.json',dict(at=time.time(),ssh_returncode=rc))
    # A disconnected SSH is not proof the service failed to start. Only observe;
    # never reauthenticate or execute start_service a second time.
    end=time.time()+(1800 if rc==0 else 60)
    while time.time()<end:
        s=observe()
        if s['status']=='verified':break
        assert s['status']!='failed',s
        time.sleep(10)
    else:raise TimeoutError('protected listener not verified; no sender launched')
    assert not [r for r in windows_rows() if r['pid']!=os.getpid()]
    save(ROOT/'handshake-verified.json',s);save(ROOT/'activation-window.json',s['window'])
    assert not (ROOT/'sender.once').exists()
    with (ROOT/'sender.stdout.log').open('xb') as out,(ROOT/'sender.stderr.log').open('xb') as err:
        p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/'send.py')],stdout=out,stderr=err,creationflags=HIDDEN)
    row=next(r for r in windows_rows() if r['pid']==p.pid)
    assert row['affinity']==4
    save(ROOT/'sender-launch.json',row)
    print('Protected service and gates verified. Sender launched. You may close this window.',flush=True)


if __name__=='__main__':
    try:main()
    except BaseException:
        save(ROOT/'entry-failure.json',dict(at=time.time(),error=traceback.format_exc()))
        raise
