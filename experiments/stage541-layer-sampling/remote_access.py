"""Bounded SSH deployment/inspection; never read identity-file contents."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
REPORT=HERE.parents[1]/'reports/stage541-layer-sampling'
REMOTE='/dev/shm/pim-stage541-20261029-v1'

def call(code,payload=None):
    cmd="python3 -B -c 'exec(bytes.fromhex(\""+code.encode().hex()+"\"))'"
    argv=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=30',
          '-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',cmd]
    p=subprocess.run(argv,input=json.dumps(payload or {}).encode(),capture_output=True,timeout=60)
    if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')+'\n'+p.stdout.decode(errors='replace'))
    return json.loads(p.stdout)

DEPLOY='''
import base64,hashlib,json,os,subprocess,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1')
x=json.load(sys.stdin)
if x['new']:r.mkdir(exist_ok=False)
assert r.is_dir() and not r.is_symlink()
for name,encoded in x['files'].items():
 assert '/' not in name and '\\\\' not in name and name not in ('.','..')
 p=r/name
 assert not p.exists(), str(p)
 data=base64.b64decode(encoded);assert len(data)<1024*1024
 p.write_bytes(data)
out=dict(files={n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in x['files']})
if x.get('launch'):
 name=x['launch'];assert name in ('build_remote.py','controller.py')
 with (r/(name+'.log')).open('xb') as log:
  p=subprocess.Popen(['python3','-B',str(r/name)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,cwd=r,start_new_session=True)
 for _ in range(100):
  st=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()
  command=Path(f'/proc/{p.pid}/cmdline').read_bytes().replace(b'\\0',b' ').decode()
  if name in command:break
  time.sleep(.01)
 assert name in command
 out['identity']=dict(pid=p.pid,start_ticks=int(st[19]),pgid=int(st[2]),sid=int(st[3]),command=command)
 (r/(name+'.launch.json')).write_text(json.dumps(out['identity']))
print(json.dumps(out))
'''

def deploy(files,new=False,launch=None,label='deploy'):
    data={p.name:base64.b64encode(p.read_bytes()).decode() for p in files}
    result=call(DEPLOY,dict(files=data,new=new,launch=launch))
    (REPORT/(label+'.json')).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--build',action='store_true');a=p.parse_args()
    if a.build:
        print(json.dumps(deploy([HERE/n for n in ('reader_patch.py','remote_common.py','build_remote.py')],
                   new=True,launch='build_remote.py',label='build-launch'),indent=2))
