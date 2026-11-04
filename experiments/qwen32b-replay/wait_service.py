"""Wait for the one authorized system service; verify it, test transport, send once."""
import ctypes,hashlib,json,os,struct,subprocess,sys,time,zlib
from pathlib import Path
from send import OUT,ROOT,SSH,SERVER,END,save

PROBE='''import json,pathlib,subprocess,os,time
r=pathlib.Path(%r)
p=r/'listener.json'
if not p.exists():print(json.dumps(dict(status='waiting')));raise SystemExit(0)
v=json.loads(p.read_text());pid=v['controller']['pid'];d=pathlib.Path('/proc')/str(pid)
assert d.exists()
ticks=int((d/'stat').read_text().rsplit(')',1)[1].split()[19])
cmd=(d/'cmdline').read_bytes().replace(bytes([0]),b' ').decode()
assert ticks==v['controller']['start_ticks'] and str(r/'controller.py') in cmd
cgtext=(d/'cgroup').read_text();assert '/system.slice/pim-qwen32b-replay-20261104.service' in cgtext
cg=pathlib.Path('/sys/fs/cgroup')/cgtext.strip().split('::')[-1].lstrip('/')
limits={n:(cg/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max','memory.swap.current']}
assert limits=={'memory.high':'max','memory.max':'max','memory.swap.max':'0','memory.swap.current':'0'}
assert not (r/'failure.json').exists() and not (r/'guard-failure.json').exists()
unit=subprocess.check_output(['systemctl','show','pim-qwen32b-replay-20261104.service','-p','InvocationID','-p','ActiveState','-p','MainPID'],text=True)
assert 'ActiveState=active' in unit
print(json.dumps(dict(status='verified',listener=v,actual=dict(pid=pid,start_ticks=ticks,command=cmd,pgid=os.getpgid(pid),sid=os.getsid(pid),affinity=sorted(os.sched_getaffinity(pid)),cgroup=cgtext),limits=limits,unit=unit,at=time.time())))
''' % SERVER

def windows_identity(pid):
    cmd=f"$c=Get-CimInstance Win32_Process -Filter 'ProcessId={pid}'; $p=Get-Process -Id {pid}; [ordered]@{{pid={pid};command=$c.CommandLine;creation_utc=$c.CreationDate.ToUniversalTime().ToString('o');creation_ticks=$c.CreationDate.ToUniversalTime().Ticks.ToString();start_utc=$p.StartTime.ToUniversalTime().ToString('o');start_ticks=$p.StartTime.ToUniversalTime().Ticks.ToString();affinity=$p.ProcessorAffinity.ToInt64()}} | ConvertTo-Json -Compress"
    return json.loads(subprocess.check_output(['powershell','-NoProfile','-Command',cmd],text=True,creationflags=subprocess.CREATE_NO_WINDOW))

def main():
    k=ctypes.windll.kernel32;k.GetCurrentProcess.restype=ctypes.c_void_p
    k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
    assert k.SetProcessAffinityMask(k.GetCurrentProcess(),1<<2)
    save(OUT/'waiter-identity.json',windows_identity(os.getpid()))
    while time.time()<END:
        r=subprocess.run(SSH+['pim-server','python3','-'],input=PROBE.encode(),capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
        if r.returncode:
            save(OUT/'wait-service-latest.json',dict(status='probe_failed',stderr=r.stderr.decode(errors='replace')[-2000:],at=time.time()));time.sleep(15);continue
        state=json.loads(r.stdout)
        save(OUT/'wait-service-latest.json',state)
        if state['status']=='verified':break
        time.sleep(10)
    else:raise TimeoutError('original deadline while waiting for system service')
    token=(OUT/'replay-session.key').read_bytes().hex()
    with (OUT/'transport-gate-ssh.log').open('xb') as log:
        p=subprocess.Popen(SSH+['-W','127.0.0.1:17736','pim-server'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
        data=bytes(range(256))*2048;compressed=zlib.compress(data,1)
        request=(json.dumps(dict(job='transport-gate',token=token))+'\n').encode()
        p.stdin.write(request);p.stdin.flush();assert p.stdout.readline()==b'READY\n'
        p.stdin.write(struct.pack('!I',len(compressed))+compressed);p.stdin.flush();result=json.loads(p.stdout.readline())
        assert result['status']=='passed' and result['sha256']==hashlib.sha256(data).hexdigest() and result['bytes']==len(data)
        p.stdin.close();p.wait(timeout=20);assert p.returncode==0;save(OUT/'transport-gate.json',result)
    with (OUT/'sender.stdout.log').open('xb') as out,(OUT/'sender.stderr.log').open('xb') as err:
        child=subprocess.Popen([sys.executable,'-B','-X','utf8',str(Path(__file__).with_name('send.py'))],stdout=out,stderr=err,creationflags=subprocess.CREATE_NO_WINDOW)
        save(OUT/'sender-launch.json',windows_identity(child.pid));status=child.wait()
    save(OUT/'waiter-result.json',dict(sender_returncode=status,at=time.time()))
    if status:raise RuntimeError('sender failed; preserved; no automatic retry')
if __name__=='__main__':
    try:main()
    except BaseException as exc:save(OUT/'waiter-failure.json',dict(error=repr(exc),at=time.time()));raise
