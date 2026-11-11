"""Deploy only frozen small sources/configuration and start the build gate."""
import base64,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path.insert(0,str(ROOT/'experiments/four-route-resume-20261108'));from prepare import remote
files={p.relative_to(OUT).as_posix():base64.b64encode(p.read_bytes()).decode() for p in (OUT/'source').rglob('*') if p.is_file()}
for name in ['source-manifest.json','baseline.json','neighborhood.json','mmu4.cfg','mmu5.cfg','gate.jsonl.gz','settings.json','job.json']:
 files[name]=base64.b64encode((OUT/name).read_bytes()).decode()
files['build_remote.py']=base64.b64encode((Path(__file__).resolve().parent/'build_remote.py').read_bytes()).decode()
code='files='+repr(files)+'\n'+r'''
import base64,hashlib,json,pathlib,shutil,subprocess,time
parent=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927');dst=parent/'neighborhood-speedup-20261111-v1'
assert min(shutil.disk_usage(parent).free,int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024)>32*1024**3
dst.mkdir(exist_ok=False);hashes={}
for name,data in files.items():
 p=dst/name;assert p.resolve().is_relative_to(dst);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(base64.b64decode(data));hashes[name]=hashlib.sha256(p.read_bytes()).hexdigest()
(dst/'deployment-manifest.json').write_text(json.dumps(hashes,indent=2)+'\n')
argv=['systemd-run','--user','--collect','--unit=pim-neighborhood-speedup-build-20261111-v1','-p','CPUQuota=200%','-p','MemoryMax=8G','-p','MemorySwapMax=0','-p','LimitCORE=0','-p','RuntimeMaxSec=1900','/usr/bin/python3','-B',str(dst/'build_remote.py')]
p=subprocess.run(argv,capture_output=True,text=True,timeout=20);assert p.returncode==0,p.stderr
print(json.dumps(dict(time=time.time(),directory=str(dst),command=argv,stderr=p.stderr,sha256=hashes)))
'''
data=remote(code,timeout=45);(OUT/'build-launch.json').write_text(json.dumps(data,indent=2)+'\n');print(json.dumps({k:v for k,v in data.items() if k!='sha256'},indent=2))
