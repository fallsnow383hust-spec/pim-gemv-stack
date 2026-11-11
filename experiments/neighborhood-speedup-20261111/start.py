"""Copy the new bounded derived input to RAM, then launch exactly two new cases."""
import base64,hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path.insert(0,str(ROOT/'experiments/four-route-resume-20261108'));from prepare import remote, SSH
receipt=json.loads((OUT/'input-receipt.json').read_text());assert receipt['accepted']
preflight=remote(r'''
import json,pathlib,shutil
root=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1');assert json.loads((root/'build-result.json').read_text())['accepted']
cache=pathlib.Path('/dev/shm/pim-neighborhood-speedup-20261111');cache.mkdir(exist_ok=False)
assert shutil.disk_usage(root).free>=32*1024**3
print(json.dumps({'cache':str(cache)}))
''')
source=OUT/'artifacts/layer001-warm1.jsonl.gz';assert source.stat().st_size==receipt['compressed_bytes']
scp=['scp','-q','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15',str(source),'pim-server:'+preflight['cache']+'/layer001-warm1.jsonl.gz']
subprocess.run(scp,check=True,timeout=300,creationflags=0x08000000)
payload={'input-receipt.json':base64.b64encode((OUT/'input-receipt.json').read_bytes()).decode(),'run_remote.py':base64.b64encode((Path(__file__).resolve().parent/'run_remote.py').read_bytes()).decode()}
code='files='+repr(payload)+'\n'+r'''
import base64,json,pathlib,subprocess,time
root=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1')
for name,value in files.items():p=root/name;assert not p.exists();p.write_bytes(base64.b64decode(value))
argv=['systemd-run','--user','--collect','--unit=pim-neighborhood-speedup-formal-20261111-v1','-p','CPUQuota=100%','-p','MemoryMax=infinity','-p','MemorySwapMax=0','-p','LimitAS=128G','-p','LimitCORE=0','-p','RuntimeMaxSec=14700','/usr/bin/python3','-B',str(root/'run_remote.py')]
p=subprocess.run(argv,capture_output=True,text=True,timeout=20);assert p.returncode==0,p.stderr
print(json.dumps(dict(time=time.time(),command=argv,stderr=p.stderr,scope='one serial 32B lane; original special 32B host reserve and AS limit, not gem5 small-kernel 1GiB budget')))
'''
launch=remote(code,timeout=40);(OUT/'formal-launch.json').write_text(json.dumps(launch,indent=2)+'\n');print(json.dumps(launch,indent=2))
