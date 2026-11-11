"""After restoring disk headroom, retain the validated baseline and rerun one case."""
import base64,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path.insert(0,str(ROOT/'experiments/four-route-resume-20261108'));from prepare import remote
plans=[]
for folder in [OUT,OUT/'cache-recovery-r1']:
 plan=json.loads((folder/'cache-offload-plan.json').read_text());assert json.loads((folder/'cache-offload-complete.json').read_text())['moved_files']==len(plan['files'])
 archive=folder/'artifacts/build-objects.tar.gz'
 with archive.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==plan['archive_sha256']
 plans.append(plan)
controller=(Path(__file__).resolve().parent/'run_remote.py').read_bytes()
payload=dict(plans=plans,controller=base64.b64encode(controller).decode())
data=remote('payload='+repr(payload)+'\n'+r'''
import base64,hashlib,json,pathlib,shutil,subprocess,time
root=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1')
prior=json.loads((root/'formal-result.json').read_text());assert not prior['accepted'] and 'host reserve' in prior['error']
baseline=next(row for row in prior['cases'] if row['name']=='baseline');assert baseline['accepted']
cleanup=[]
for plan in payload['plans']:
 archive=pathlib.Path(plan['archive']);assert archive.name=='objects.tar.gz' and archive.parent.name in ('pim-neighborhood-cache-20261111','pim-neighborhood-cache-20261111-r1') and archive.parent.parent==pathlib.Path('/dev/shm')
 with archive.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==plan['archive_sha256']
 archive.unlink();cleanup.append(str(archive))
dst=root/'neighborhood-recovery-r1';dst.mkdir(exist_ok=False)
for name in ['pim_ooo','build-result.json','source-manifest.json','deployment-manifest.json','input-receipt.json','baseline.json','neighborhood.json','mmu4.cfg','job.json']:(dst/name).hardlink_to(root/name)
(dst/'formal-baseline').mkdir();(dst/'formal-baseline/output.json').hardlink_to(root/'formal-baseline/output.json')
(dst/'retained-baseline.json').write_text(json.dumps(baseline,indent=2)+'\n')
(dst/'run_remote.py').write_bytes(base64.b64decode(payload['controller']))
mem=int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024;disk=shutil.disk_usage(root).free
assert mem>=50*1024**3 and disk>=32*1024**3
argv=['systemd-run','--user','--collect','--unit=pim-neighborhood-speedup-formal-20261111-r1','-p','CPUQuota=100%','-p','MemoryMax=infinity','-p','MemorySwapMax=0','-p','LimitAS=128G','-p','LimitCORE=0','-p','RuntimeMaxSec=7350','/usr/bin/python3','-B',str(dst/'run_remote.py'),'--neighborhood-only']
p=subprocess.run(argv,capture_output=True,text=True,timeout=20);assert p.returncode==0,p.stderr
print(json.dumps(dict(time=time.time(),directory=str(dst),retained_baseline_cycles=baseline['metrics']['cycles'],command=argv,stderr=p.stderr,mem_available=mem,disk_free=disk,ram_compressed_archives_removed=cleanup,controller_sha256=hashlib.sha256((dst/'run_remote.py').read_bytes()).hexdigest())))
''',timeout=55)
(OUT/'recovery-launch.json').write_text(json.dumps(data,indent=2)+'\n');print(json.dumps(data,indent=2))
