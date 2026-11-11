"""Collect source/runtime receipts and complete summaries without transferring inputs."""
import argparse,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path.insert(0,str(ROOT/'experiments/four-route-resume-20261108'));from prepare import remote
ap=argparse.ArgumentParser();ap.add_argument('--label',required=True);ap.add_argument('--recovery',action='store_true');args=ap.parse_args();assert args.label.replace('-','').isalnum()
data=remote('recovery='+repr(args.recovery)+'\n'+r'''
import hashlib,json,pathlib,subprocess,time
root=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1')
if recovery:root=root/'neighborhood-recovery-r1'
out=dict(time=time.time(),json_files={},json_sha256={},logs={})
for name in ['build-result.json','source-manifest.json','deployment-manifest.json','upstream-build-commands.json','formal-state.json','formal-result.json','input-receipt.json','resources.json','gate-baseline.json','gate-neighborhood.json','formal-baseline/output.json','formal-neighborhood/output.json']:
 p=root/name
 if p.exists():
  assert p.stat().st_size<16*1024**2,(name,p.stat().st_size)
  out['json_files'][name]=json.loads(p.read_text())
  out['json_sha256'][name]=hashlib.sha256(p.read_bytes()).hexdigest()
for p in list(root.glob('*.log'))+list(root.glob('formal-*/sim.log')):
 text=p.read_text(errors='replace');out['logs'][str(p.relative_to(root))]=text if len(text)<10000 else text[:1500]+'\n[large final summary retained as output.json]\n'+text[-800:]
out['services']={}
for name in ['pim_ooo','run_remote.py']:
 p=root/name
 if p.exists():
  with p.open('rb') as f:out[name+'_sha256']=hashlib.file_digest(f,'sha256').hexdigest()
for name in ['pim-neighborhood-speedup-build-20261111-v1','pim-neighborhood-speedup-formal-20261111-v1','pim-neighborhood-speedup-formal-20261111-r1']:
 out['services'][name]=subprocess.run(['systemctl','--user','show',name,'-p','ActiveState','-p','MainPID','-p','CPUQuotaPerSecUSec','-p','MemoryMax','-p','MemorySwapMax','-p','LimitAS','-p','InvocationID'],capture_output=True,text=True).stdout
print(json.dumps(out))
''',timeout=45)
folder=OUT/'evidence';folder.mkdir(exist_ok=True);target=folder/(args.label+'.json');assert not target.exists();target.write_text(json.dumps(data,indent=2)+'\n')
build=data['json_files'].get('build-result.json',{});formal=data['json_files'].get('formal-result.json',{})
print(json.dumps(dict(saved=str(target),build_accepted=build.get('accepted'),formal={k:v for k,v in formal.items() if k not in ['cases','traceback']},services=data['services']),indent=2))
