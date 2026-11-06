"""Interactive authentication, then exactly one sender. No timer runs while waiting for sudo."""
import ctypes,json,os,subprocess,sys,time
from pathlib import Path
from continuation_contract import PORT,SERVER,UNIT,manifest,once,read

OUT=Path(__file__).resolve().parent
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','pim-server']

def pin():
    k=ctypes.windll.kernel32;k.GetCurrentProcess.restype=ctypes.c_void_p
    k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
    assert k.SetProcessAffinityMask(k.GetCurrentProcess(),1<<2)

def windows_rows():
    ps=r'''$ErrorActionPreference='Stop'; $rows=@(Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^(python|pythonw|ssh)\.exe$' -and
    ($_.CommandLine -match 'qwen32b-replay[^ ]*[/\\](send|wait_service|audit_completed|auth_entry)\.py|127\.0\.0\.1:(?:1773[6789]|17740)|qwen32b-replay-[^ ]+/start_service\.py')
    } | ForEach-Object {$p=Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue
    if($p){[ordered]@{pid=$_.ProcessId;command=$_.CommandLine;parent=$_.ParentProcessId;
    creation_ticks=$_.CreationDate.ToUniversalTime().Ticks.ToString();start_ticks=$p.StartTime.ToUniversalTime().Ticks.ToString();affinity=$p.ProcessorAffinity.ToInt64()}}})
    ConvertTo-Json -InputObject $rows -Depth 5 -Compress'''
    return json.loads(subprocess.check_output(['powershell','-NoProfile','-Command',ps],text=True,creationflags=subprocess.CREATE_NO_WINDOW))

def observe():
    code="import sys,json;sys.path.insert(0,%r);import continuation_contract as c;print(json.dumps(c.verified_live(c.SERVER)))"%SERVER
    p=subprocess.run(SSH+['python3 -B -'],input=code.encode(),capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    assert p.returncode==0,p.stderr.decode(errors='replace')[-1500:]
    return json.loads(p.stdout)

def dispatch(s):
    assert s['status']=='verified'
    assert not any(v['pid']!=os.getpid() for v in windows_rows()),'another replay/SSH helper is still present'
    assert not any((OUT/n).exists() for n in ['sender.once','sender-failure.json','dispatch.once','sender-launch.json'])
    once(OUT/'dispatch.once',{'at':time.time(),'invocation':s['unit']['InvocationID']})
    once(OUT/'handshake-verified.json',s)
    once(OUT/'activation-window.json',s['window'])
    with (OUT/'sender.stdout.log').open('xb') as out,(OUT/'sender.stderr.log').open('xb') as err:
        p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(OUT/'send.py')],stdout=out,stderr=err,creationflags=subprocess.CREATE_NO_WINDOW)
    row=next(v for v in windows_rows() if v['pid']==p.pid)
    assert row['affinity']==4 and str(OUT/'send.py') in row['command']
    once(OUT/'sender-launch.json',row)
    print('已核验系统服务并启动最后一项发送器。可以关闭此窗口。',flush=True)

def main():
    pin();manifest(OUT)
    assert not any(v['pid']!=os.getpid() for v in windows_rows()),'another replay or authentication helper is present'
    if sys.argv[1:]==['--dispatch-existing']:
        # Only after a live protected service proof if the interactive connection
        # vanished after systemd accepted it; never starts/authenticates a service.
        return dispatch(observe())
    assert not sys.argv[1:] and not (OUT/'dispatch.once').exists()
    once(OUT/'entry.once',{'at':time.time(),'pid':os.getpid(),'clock_started':False})
    print('仅补 head_tail-warm4。请输入服务器 sudo 密码；两小时从系统服务实际启动时起算。',flush=True)
    interactive=list(SSH);interactive[1]='-tt'
    rc=subprocess.run(interactive+['python3 -B '+SERVER+'/start_service.py']).returncode
    once(OUT/'authentication-return.json',{'at':time.time(),'ssh_returncode':rc})
    # A disconnected SSH is not proof that systemd did or did not accept the unit.
    for _ in range(20 if rc==0 else 2):
        s=observe()
        if s['status']=='verified':return dispatch(s)
        if s['status']=='failed':raise RuntimeError(s)
        time.sleep(1)
    raise RuntimeError('protected service was not observed; no sender started')

if __name__=='__main__':
    try:main()
    except BaseException as e:
        p=OUT/'entry-failure.json'
        if not p.exists():once(p,{'at':time.time(),'error':repr(e)})
        raise
