"""Freeze small sources and launch a development gate within existing bounds."""
import argparse,base64,hashlib,json,subprocess
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--attempt',required=True);a=p.parse_args()
assert a.attempt.replace('-','').isalnum();root=Path(__file__).resolve().parent
paths=[root/'BASE.json',root/'prepare_variant.py',root/'neighborhood.cc',root/'neighborhood_tests.cc',root/'run_remote.py']+list((root/'reference').glob('*'))
files={v.relative_to(root).as_posix():base64.b64encode(v.read_bytes()).decode() for v in paths if v.is_file()}
payload=dict(attempt=a.attempt,files=files)
code='payload='+repr(payload)+'\n'+r'''
import base64,hashlib,json,pathlib,shutil,subprocess,time
workspace=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
available=next(int(s.split()[1])*1024 for s in pathlib.Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:'))
assert min(available,shutil.disk_usage(workspace).free)>32*1024**3+128*1024**2
active=subprocess.run(['systemctl','--user','list-units','pim-neighborhood-*','--state=running','--no-legend'],capture_output=True,text=True).stdout;assert not active.strip(),active
dst=workspace/payload['attempt'];dst.mkdir(exist_ok=False);hashes={}
for name,encoded in payload['files'].items():
 p=dst/name;assert p.resolve().is_relative_to(dst);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(base64.b64decode(encoded));hashes[name]=hashlib.sha256(p.read_bytes()).hexdigest()
(dst/'source-manifest.json').write_text(json.dumps(hashes,indent=2)+'\n')
command=['systemd-run','--user','--collect','--unit=pim-'+payload['attempt'],'-p','MemoryMax=8G','-p','MemorySwapMax=0','-p','CPUQuota=200%','-p','LimitCORE=0','-p','RuntimeMaxSec=1000','/usr/bin/python3','-B',str(dst/'run_remote.py')]
r=subprocess.run(command,capture_output=True,text=True,timeout=20)
print(json.dumps(dict(time=time.time(),command=command,sha256=hashes,returncode=r.returncode,stdout=r.stdout,stderr=r.stderr,directory=str(dst))))
'''
ssh=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','pim-server','python3','-B','-']
r=subprocess.run(ssh,input=code.encode(),capture_output=True,timeout=45);assert r.returncode==0,r.stderr.decode(errors='replace')
result=json.loads(r.stdout);assert result['returncode']==0,result
assert result['sha256']=={v.relative_to(root).as_posix():hashlib.sha256(v.read_bytes()).hexdigest() for v in paths if v.is_file()}
evidence=root/'evidence';evidence.mkdir(exist_ok=True);path=evidence/(a.attempt+'-launch.json');assert not path.exists();path.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k!='sha256'},indent=2))
