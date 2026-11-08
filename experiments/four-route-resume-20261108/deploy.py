"""Small-file deployment and bounded PT5 rebuild; never launches formal jobs."""
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys
import time
from prepare import OUT,BASE,REMOTE,SSH,read,write,sha,remote

def upload(route):
    local=OUT/route
    source=local/'bundle' if route=='full' else local
    target={'full':'/dev/shm/pim-full-resume-20261108-v1','pt5':'/dev/shm/pim-pt5-resume-20261108-v1','thirtytwo':REMOTE+'/thirtytwo'}[route]
    paths={p.relative_to(source).as_posix():p for p in source.rglob('*') if p.is_file()}
    if route=='pt5':
        approved=set(read(source/'runtime-manifest.json')['files'])|{'runtime-manifest.json','build_remote.py','small_gates.py','source-manifest.json','mmu4.cfg','synthetic.jsonl','frozen-build.json','collector.py'}
        paths={n:p for n,p in paths.items() if n in approved or n.startswith('source/')}
    assert all(p.stat().st_size<8*2**20 for p in paths.values())
    payload={n:base64.b64encode(p.read_bytes()).decode() for n,p in paths.items()}
    assert sum(p.stat().st_size for p in paths.values())<32*2**20
    code='''import base64,hashlib,json,pathlib,os,shutil
root=pathlib.Path(TARGET);root.mkdir(parents=True,exist_ok=False)
files=FILES
for rel,b in files.items():
 p=root/rel;assert p.resolve().is_relative_to(root.resolve())
 p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(base64.b64decode(b))
out=dict(root=str(root),files={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in files},started=False)
if ROUTE=='thirtytwo':
 old=pathlib.Path(BASE)/'qwen32b-replay-20261104-v1'
 for name in ['experiment','stock','gate.jsonl.gz']:
  assert (old/name).stat().st_size<32*1024**2
  shutil.copyfile(old/name,root/name)
 key=os.urandom(32)
 with os.fdopen(os.open(root/'replay-session.key',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(key)
 out['private_material']=base64.b64encode(key).decode()
print(json.dumps(out))
'''.replace('TARGET',repr(target)).replace('FILES',repr(payload)).replace('ROUTE',repr(route)).replace('BASE',repr(BASE))
    expected={n:sha(p) for n,p in paths.items()}
    result=remote(code,120)
    if 'private_material' in result:
        key=base64.b64decode(result.pop('private_material'))
        with (local/'replay-session.key').open('xb') as f:f.write(key)
    write(local/'deployment.json',result)
    assert result['files']==expected
    checked=remote("import json,pathlib,hashlib;r=pathlib.Path(%r);print(json.dumps({n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in %r}))"%(target,list(paths)))
    assert checked==result['files']
    write(local/'deployment-independent.json',dict(time=time.time(),files=checked,started=False))
    print(json.dumps(dict(route=route,status='deployed_not_started',files=len(paths))))

def build():
    root='/dev/shm/pim-pt5-resume-20261108-v1'
    command='python3 -B '+root+'/build_remote.py link-fix'
    p=subprocess.run(SSH+[command],capture_output=True,timeout=1850,creationflags=0x08000000)
    write(OUT/'pt5/rebuild-process.json',dict(time=time.time(),returncode=p.returncode,stdout=p.stdout.decode(errors='replace')[-2000:],stderr=p.stderr.decode(errors='replace')[-3000:]))
    assert p.returncode==0,p.stderr.decode(errors='replace')[-1500:]
    p=subprocess.run(SSH+['python3 -B '+root+'/small_gates.py'],capture_output=True,timeout=600,creationflags=0x08000000)
    write(OUT/'pt5/regate-process.json',dict(time=time.time(),returncode=p.returncode,stderr=p.stderr.decode(errors='replace')[-3000:]))
    assert p.returncode==0,p.stderr.decode(errors='replace')[-1500:]
    result=remote('''import pathlib,json,hashlib
r=pathlib.Path(%r)
files=['build-complete.json','small-gates-passed.json','build-4-link-fix/binary.json','build-5-link-fix/binary.json']
print(json.dumps({n:json.loads((r/n).read_text()) for n in files}))
'''%root)
    write(OUT/'pt5/rebuild-verified.json',result)
    for n in ['build-complete.json','small-gates-passed.json']:write(OUT/'pt5'/n,result[n])
    names=['runtime.py','controller.py','validate.py','validate_base.py','stream_native.py','jobs.json','manifest.json','smollm17-settings.json','qwen7b-settings.json','mmu5.cfg','build-complete.json','small-gates-passed.json']
    manifest=dict(binary_sha256=result['build-5-link-fix/binary.json']['sha256'],files={n:sha(OUT/'pt5'/n) for n in names})
    write(OUT/'pt5/runtime-manifest.json',manifest)
    receipt=remote("import pathlib,json,hashlib;r=pathlib.Path(%r);m=%r;assert all(hashlib.sha256((r/n).read_bytes()).hexdigest()==h for n,h in m['files'].items());p=r/'runtime-manifest.json';p.write_text(json.dumps(m));print(json.dumps({'verified':True,'binary':m['binary_sha256']}))"%(root,manifest))
    write(OUT/'pt5/runtime-verified.json',receipt)
    print(json.dumps(dict(status='rebuilt_and_regated',**receipt)))

if __name__=='__main__':
    if sys.argv[1:]==['build']:build()
    elif len(sys.argv)==2:upload(sys.argv[1])
    else:raise SystemExit('full | pt5 | thirtytwo | build')
