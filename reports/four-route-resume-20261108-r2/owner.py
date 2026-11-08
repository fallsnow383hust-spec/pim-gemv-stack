"""Local finite collectors and verified 32B dispatch; no scheduled chat automation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parent
REMOTE='/home/xfy/projects/pim-gemv-stack-stage512-20260927/four-route-resume-20261108-r2'
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','pim-server']
HIDDEN=0x08000000
CHILDREN=[]
HOLD=None
def save(p,v):
    q=p.with_suffix('.writing');q.write_text(json.dumps(v,indent=2),encoding='utf8');q.replace(p)
def remote(code):
    p=subprocess.run(SSH+['python3','-B','-'],input=code.encode(),capture_output=True,timeout=90,creationflags=HIDDEN)
    assert p.returncode==0,p.stderr.decode(errors='replace')[-1000:]
    return json.loads(p.stdout)
def child(folder,script):
    with (folder/(script+'.stdout.log')).open('xb') as out,(folder/(script+'.stderr.log')).open('xb') as err:
        p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(folder/script)],stdout=out,stderr=err,creationflags=HIDDEN,cwd=folder)
    CHILDREN.append(p)
    ps="[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); $r=Get-CimInstance Win32_Process -Filter 'ProcessId = %d'; $p=Get-Process -Id %d -ErrorAction Stop; [ordered]@{pid=$r.ProcessId;parent=$r.ParentProcessId;command=$r.CommandLine;creation_ticks=$r.CreationDate.ToUniversalTime().Ticks.ToString();start_ticks=$p.StartTime.ToUniversalTime().Ticks.ToString();affinity=$p.ProcessorAffinity.ToInt64()} | ConvertTo-Json -Compress"%(p.pid,p.pid)
    for attempt in range(10):
        assert p.poll() is None,(script,'child exited; inspect preserved stderr')
        query=subprocess.run(['powershell','-NoProfile','-Command',ps],text=True,encoding='utf8',capture_output=True,check=True,creationflags=HIDDEN)
        row=json.loads(query.stdout)
        assert row['pid']==p.pid and row['parent']==os.getpid() and str(folder/script) in row['command']
        # CIM may round creation time; retain both independent values and allow
        # only sub-millisecond precision differences for this unreaped child.
        assert abs(int(row['creation_ticks'])-int(row['start_ticks']))<10000
        if script!='send.py' or row['affinity']==4:break
        time.sleep(.2)
    else:raise RuntimeError('sender affinity not CPU2; no identity acceptance')
    save(folder/(script+'.launch.json'),dict(time=time.time(),identity=row,argv=[sys.executable,'-B','-X','utf8',str(folder/script)]))
    return p
def summarize(statuses):
    accepted=[]
    for p in (ROOT/'thirtytwo/accepted').glob('*/acceptance.json'):
        row=json.loads(p.read_bytes())
        if row.get('status')=='accepted':accepted.append(row['job'])
    pt5=len(list((ROOT/'pt5/accepted').glob('*/acceptance.json')))
    full=len(list((ROOT/'full/accepted').glob('*.json')))
    baseline=int('head_tail-warm4' in accepted)
    value=dict(time=time.time(),children=statuses,baseline=dict(accepted=13+baseline,total=14),
               oracle=dict(accepted=21+len(accepted)-baseline,total=66),full=dict(accepted=21+full,total=54),
               pt5=dict(accepted=pt5,total=168),source='local independent acceptance receipts only')
    save(ROOT/'CURRENT_STATUS.json',value)
def verify32():
    return remote('''import os,pathlib,subprocess,json,hashlib
r=pathlib.Path(%r)/'thirtytwo'
if (r/'failure.json').exists():raise RuntimeError((r/'failure.json').read_text())
if not (r/'listener.json').exists():print(json.dumps({'ready':False}));raise SystemExit
w=json.loads((r/'activation-window.json').read_text());old=w['controller'];pid=old['pid'];p=pathlib.Path('/proc',str(pid))
fields=(p/'stat').read_text().rsplit(')',1)[1].split();cmd=(p/'cmdline').read_bytes().split(bytes([0]))[:-1]
assert int(fields[19])==old['start_ticks'] and os.getpgid(pid)==old['pgid'] and os.getsid(pid)==old['sid']
assert cmd==[b'/usr/bin/python3',b'-B',str(r/'controller.py').encode()]
assert sorted(os.sched_getaffinity(pid))==[2]
u=subprocess.check_output(['systemctl','--user','show',w['unit'],'-p','MainPID','-p','InvocationID','-p','ControlGroup','-p','User','-p','LimitAS'],text=True)
u=dict(s.split('=',1) for s in u.splitlines())
assert u['MainPID']==str(pid) and u['InvocationID']==w['invocation'] and u['User']=='xfy'
assert u['ControlGroup']=='/user.slice/user-1001.slice/user@1001.service/app.slice/'+w['unit'] and int(u['LimitAS'])==128*1024**3
cg=pathlib.Path('/sys/fs/cgroup'+u['ControlGroup']);limits={n:(cg/n).read_text().strip() for n in ['memory.max','memory.high','memory.swap.max','memory.swap.current']}
assert limits=={'memory.max':'max','memory.high':'max','memory.swap.max':'0','memory.swap.current':'0'}
m=json.loads((r/'manifest.json').read_text());assert all(hashlib.sha256((r/n).read_bytes()).hexdigest()==h for n,h in m['files'].items())
print(json.dumps({'ready':True,'window':w,'unit':u,'limits':limits}))
'''%REMOTE)
def main():
    global HOLD
    import msvcrt
    lock=(ROOT/'owner.lock').open('a+b');lock.seek(0);lock.write(b'1');lock.flush();lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    with (ROOT/'owner.once').open('x') as f:f.write(str(time.time()))
    hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 264600 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=HIDDEN)
    HOLD=hold
    assert hold.stdout.readline().strip()==b'READY'
    save(ROOT/'session-hold.json',dict(pid=hold.pid,time=time.time(),max_seconds=264600))
    children={'pt5':child(ROOT/'pt5','collector.py'),'full':child(ROOT/'full','collector_new.py')}
    save(ROOT/'owner-ready.json',dict(pid=os.getpid(),time=time.time(),children={n:p.pid for n,p in children.items()}))
    deadline=time.time()+3600
    while time.time()<deadline:
        try:state=verify32()
        except Exception as exc:
            save(ROOT/'dispatch-query-error.json',dict(time=time.time(),error=repr(exc)));time.sleep(10);continue
        if state['ready']:break
        time.sleep(5)
    else:raise TimeoutError('32B activation not verified within one hour; no sender launched')
    save(ROOT/'thirtytwo/handshake-verified.json',state)
    save(ROOT/'thirtytwo/activation-window.json',state['window'])
    children['thirtytwo']=child(ROOT/'thirtytwo','send.py')
    end=max(1794291038.9971867,time.time()+72*3600)+600
    while time.time()<end:
        assert hold.poll() is None,'persistent SSH session ended; inspect tmpfs and active services'
        statuses={n:p.poll() for n,p in children.items()}
        save(ROOT/'OWNER_STATUS.json',dict(time=time.time(),children=statuses))
        summarize(statuses)
        if all(rc is not None for rc in statuses.values()):break
        time.sleep(30)
    save(ROOT/'owner-exit.json',dict(time=time.time(),children={n:p.poll() for n,p in children.items()}))
    hold.stdin.close();hold.wait(timeout=30)

def preserve_session_after_failure():
    # A supervisor failure must not close the login session while an already
    # launched collector/service is still working in tmpfs. No service is started.
    if HOLD is None or HOLD.poll() is not None:return
    until=time.time()+72*3600
    while time.time()<until and HOLD.poll() is None:
        alive=any(p.poll() is None for p in CHILDREN)
        try:
            units=remote("import subprocess,json;names=['pim-pt5-resume-20261108-r2.service','pim-qwen32b-resume-20261108-r2.service','pim-full-resume-20261108-r2.service'];out={};\nfor name in names:\n p=subprocess.run(['systemctl','--user','show',name,'-p','ActiveState','-p','MainPID'],capture_output=True,text=True,check=True);out[name]=dict(s.split('=',1) for s in p.stdout.splitlines())\nprint(json.dumps(out))")
            active=any(u['MainPID']!='0' or u['ActiveState'] not in ('inactive','failed') for u in units.values())
            save(ROOT/'failure-session-status.json',dict(time=time.time(),local_children_alive=alive,units=units))
            if not alive and not active:break
        except Exception as exc:
            save(ROOT/'failure-session-query-error.json',dict(time=time.time(),error=repr(exc)))
        time.sleep(30)
    if HOLD.poll() is None:
        HOLD.stdin.close();HOLD.wait(timeout=30)

if __name__=='__main__':
    try:main()
    except BaseException:
        save(ROOT/'owner-failure.json',dict(time=time.time(),error=traceback.format_exc()))
        preserve_session_after_failure()
        raise
