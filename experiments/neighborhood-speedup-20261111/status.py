import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path.insert(0,str(ROOT/'experiments/four-route-resume-20261108'));from prepare import remote
data=remote('recovery='+repr('--recovery' in sys.argv)+'\n'+r'''
import json,pathlib,subprocess,time,os
root=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1')
if recovery:root=root/'neighborhood-recovery-r1'
out=dict(time=time.time())
for name in ['build-result.json','formal-state.json','formal-result.json']:
 p=root/name
 if p.exists():
  value=json.loads(p.read_text());out[name]={k:v for k,v in value.items() if k not in ('commands','cases')}
  if name=='formal-result.json':out[name]['cases']=[{**{k:v for k,v in row.items() if k not in ('command','metrics')},'cycles':row.get('metrics',{}).get('cycles')} for row in value.get('cases',[])]
out['service']=subprocess.run(['systemctl','--user','show','pim-neighborhood-speedup-build-20261111-v1','-p','ActiveState','-p','MainPID'],capture_output=True,text=True).stdout
out['recent_logs']={str(p.relative_to(root)):[s for s in p.read_text(errors='replace').splitlines() if s.startswith(('STAGE511_PROGRESS','pim_ooo:','FAIL','ERROR'))][-2:] for p in list(root.glob('formal-*/sim.log'))}
state=root/'formal-state.json'
if state.exists():
 live=json.loads(state.read_text());pid=live.get('pid')
 if pid:
  try:
   proc=pathlib.Path('/proc',str(pid));stat=(proc/'stat').read_text().rsplit(')',1)[1].split()
   if int(stat[19])==live['identity']['start_ticks']:
    out['live_process']={'pid':pid,'start_ticks':int(stat[19]),'cpu_ticks':int(stat[11])+int(stat[12]),'memory_lines':[s for s in (proc/'status').read_text().splitlines() if s.startswith(('VmRSS:','VmSwap:'))]}
    for fd in (proc/'fd').iterdir():
     try:
      if os.readlink(fd)=='/dev/shm/pim-neighborhood-speedup-20261111/layer001-warm1.jsonl.gz':
       position=int((proc/'fdinfo'/fd.name).read_text().split('pos:')[1].split()[0]);out['live_process']['compressed_input_read_bytes']=position
     except OSError:pass
  except OSError:pass
out['formal_service']=subprocess.run(['systemctl','--user','show','pim-neighborhood-speedup-formal-20261111-r1' if recovery else 'pim-neighborhood-speedup-formal-20261111-v1','-p','ActiveState','-p','MainPID','-p','CPUQuotaPerSecUSec','-p','MemorySwapMax','-p','LimitAS'],capture_output=True,text=True).stdout
old=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-v1/resources.jsonl')
if old.exists():
 rows=[json.loads(s) for s in old.read_text().splitlines() if s.strip()];out['legacy_32b_peak_rss']=max(r.get('rss',0) for r in rows)
print(json.dumps(out))
''',timeout=35)
for name in ['input-progress.json','input-receipt.json','input-failure.json']:
 if (OUT/name).exists():data[name]=json.loads((OUT/name).read_text())
(OUT/'status-current.json').write_text(json.dumps(data,indent=2)+'\n');print(json.dumps(data,indent=2))
