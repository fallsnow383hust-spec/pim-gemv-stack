"""Deploy checked files, wait for collector readiness, then start user services."""
import base64
import hashlib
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
def save(p,v):p.write_text(json.dumps(v,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
def remote(code):
    p=subprocess.run(SSH+['python3','-B','-'],input=code.encode(),capture_output=True,timeout=120,creationflags=HIDDEN)
    assert p.returncode==0,p.stderr.decode(errors='replace')[-3000:]
    return json.loads(p.stdout)
def deploy(route):
    base=ROOT/route;source=base/'bundle' if route=='full' else base
    if route=='full':names=[p.name for p in source.iterdir() if p.is_file()]
    else:
        m=json.loads((base/('runtime-manifest.json' if route=='pt5' else 'manifest.json')).read_bytes())
        names=[*m['files'],('runtime-manifest.json' if route=='pt5' else 'manifest.json')]
        if route=='pt5':names+=['build-5-link-fix/pim_ooo']
    target={'full':'/dev/shm/pim-full-resume-20261108-r2','pt5':'/dev/shm/pim-pt5-resume-20261108-r2','thirtytwo':REMOTE+'/thirtytwo'}[route]
    files={n:base64.b64encode((source/n).read_bytes()).decode() for n in names}
    expected={n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in names}
    code='''import pathlib,base64,hashlib,json,shutil,os
r=pathlib.Path(TARGET);r.mkdir(parents=True,exist_ok=False);files=FILES
for n,b in files.items():
 p=r/n;assert p.resolve().is_relative_to(r.resolve());p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(base64.b64decode(b))
out={'files':{n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in files},'started':False}
if ROUTE=='thirtytwo':
 old=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-v1')
 for n in ['experiment','stock','gate.jsonl.gz']:
  assert (old/n).stat().st_size<32*1024**2;shutil.copyfile(old/n,r/n)
 key=os.urandom(32)
 with os.fdopen(os.open(r/'replay-session.key',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(key)
 out['private_material']=base64.b64encode(key).decode()
print(json.dumps(out))
'''.replace('TARGET',repr(target)).replace('FILES',repr(files)).replace('ROUTE',repr(route))
    result=remote(code)
    if 'private_material' in result:
        key=base64.b64decode(result.pop('private_material'))
        with (base/'replay-session.key').open('xb') as f:f.write(key)
    assert result['files']==expected
    save(base/'deployment.json',result)
    checked=remote("import pathlib,hashlib,json;r=pathlib.Path(%r);print(json.dumps({n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in %r}))"%(target,names))
    assert checked==expected
    save(base/'deployment-independent.json',dict(time=time.time(),files=checked,verified=True))
def main():
    assert json.loads((ROOT/'VALIDATION.json').read_bytes())['passed']
    with (ROOT/'launch.once').open('x') as f:f.write(str(time.time()))
    hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 3600 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=HIDDEN)
    assert hold.stdout.readline().strip()==b'READY'
    save(ROOT/'deployment-session.json',dict(pid=hold.pid,time=time.time()))
    for route in ('pt5','thirtytwo','full'):deploy(route)
    data=(ROOT/'server_start.py').read_bytes()
    remote("import pathlib,base64,json;p=pathlib.Path(%r)/'server_start.py';assert not p.exists();p.write_bytes(base64.b64decode(%r));print(json.dumps({'stored':True}))"%(REMOTE,base64.b64encode(data).decode()))
    with (ROOT/'owner.stdout.log').open('xb') as out,(ROOT/'owner.stderr.log').open('xb') as err:
        owner=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/'owner.py')],stdout=out,stderr=err,creationflags=HIDDEN)
    save(ROOT/'owner-launch.json',dict(pid=owner.pid,time=time.time(),command=[sys.executable,'-B','-X','utf8',str(ROOT/'owner.py')]))
    until=time.time()+60
    while time.time()<until:
        assert owner.poll() is None,'local owner failed; remote service dispatch blocked'
        p=ROOT/'owner-ready.json'
        if p.exists() and json.loads(p.read_bytes())['pid']==owner.pid:break
        time.sleep(.5)
    else:raise TimeoutError('collector readiness absent; no service dispatch')
    with (ROOT/'server-start.stdout.log').open('xb') as out,(ROOT/'server-start.stderr.log').open('xb') as err:
        started=subprocess.run(SSH+['python3','-B',REMOTE+'/server_start.py'],stdout=out,stderr=err,timeout=2400,creationflags=HIDDEN)
    save(ROOT/'server-start-return.json',dict(time=time.time(),returncode=started.returncode))
    assert started.returncode==0,'start sequence incomplete; inspect service state before any action'
    hold.stdin.close();hold.wait(timeout=30)
    save(ROOT/'dispatch-complete.json',dict(time=time.time(),owner_pid=owner.pid,owner_alive=owner.poll() is None))
if __name__=='__main__':
    try:main()
    except BaseException:
        save(ROOT/'launch-failure.json',dict(time=time.time(),error=traceback.format_exc()))
        raise
