"""Independent archived-evidence checks, including identities and exact timing sums."""
import json
from pathlib import Path
from client import REPORT,ROOT,read,save
from audit import sha,MODES,verify,digest
def main():
 expected={m+'-'+v for m in ('smollm17','qwen7b') for v in MODES}
 assert {p.stem for p in (REPORT/'accepted').glob('*.json')}==expected
 checked=0;gates=0;intervals=[];all_identities=[];requests=0;instructions=0
 plan=read(REPORT/'manifest.json')
 for f in (REPORT/'raw').glob('*/accepted.json'):
  r=read(f)
  for n,h in r['evidence'].items():assert sha(f.parent/n)==h;checked+=1
  launch=read(f.parent/'launch.json')
  for role in ('sim','producer'):
   p=launch[role];assert p['start_ticks']>0 and p['pid']==p['pgid']==p['sid'] and len(p['affinity'])==1
   all_identities.append(p)
  if f.parent.name.startswith('gate-'):gates+=1;continue
  model,mode=f.parent.name.split('-',1)
  assert ROOT+'/'+f.parent.name+'/config.json' in launch['sim']['command']
  assert model+'-layer-005.jsonl.gz' in launch['producer']['command']
  accepted=read(REPORT/'accepted'/(f.parent.name+'.json'))
  assert accepted['archive_sha256']==sha(f.parent/'evidence.tgz')
  ref=read(REPORT/(model+'-reference.json'))
  independently=verify(f.parent,model,mode,plan['models'][model],ref)
  for k,v in independently.items():assert digest(v)==digest(accepted[k]),(f.parent.name,k)
  m=read(f.parent/'output.json')['summary']['measurement'];obs=read(f.parent/'observer.json')
  chosen=obs['selected'][0];critical=m['pim_critical_subaddress']
  assert chosen['sum'][0]==critical['submission_wait_cycles']['sum']
  assert sum(chosen['sum'][1:])==critical['service_cycles']['sum']
  for index,path in [(1,'l1'),(2,'stlb'),(3,'walk')]:assert obs['selected'][index]['count']==critical['path_counts'].get(path,0)
  assert obs['tied_all'][0]['count']>=obs['retired_pim'] and obs['selected'][4]['count']==0
  assert chosen['capacity'][0]<=chosen['sum'][3] and chosen['capacity'][1]<=chosen['sum'][8]
  requests+=obs['checked'];instructions+=obs['retired_pim']
  cpus={launch[role]['affinity'][0] for role in ('sim','producer')};assert len(cpus)==2 and cpus<=set(range(8,24))
  intervals.append(dict(case=f.parent.name,start=launch['utc'],end=r['utc'],cpus=cpus))
 for i,a in enumerate(intervals):
  for b in intervals[i+1:]:
   if a['start']<b['end'] and b['start']<a['end']:assert a['cpus'].isdisjoint(b['cpus']),(a,b)
 assert gates==8 and read(REPORT/'raw/gate-base-stock/output.json')==read(REPORT/'raw/gate-base-experiment/output.json')
 for model in ('smollm17','qwen7b'):
  orders={read(REPORT/'accepted'/(model+'-'+m+'.json'))['physical_order'] for m in MODES};assert len(orders)==1
  prior=read(REPORT.parent/'llm-tlb-conflict-burst/raw'/(model+'-base')/'observer.json')['physical_order'];assert orders=={prior}
 topology=read(REPORT/'live-identity.json')['cpu_topology']
 cores={int(s.split(',')[0]):tuple(s.split(',')[1:3]) for s in topology.splitlines() if s and not s.startswith('#')}
 assert len({cores[c] for c in range(8,24)})==16
 prior=read(REPORT.parent/'qwen7b-mshr-layer5/raw/frozen-16/output.json')['summary']
 current=read(REPORT/'raw/qwen7b-l16/output.json')['summary']
 assert prior['measurement']==current['measurement'] and prior['cycles']==current['cycles'],'prior L1-only test changed'
 resources=read(REPORT/'summary.json')['resources'];assert resources['samples']>0
 closed=read(REPORT/'closeout.json')
 assert closed['processes_absent'] and closed['root_absent'] and closed['evidence_sha_checked']==checked
 assert json.loads((REPORT/'local-closeout.json').read_text(encoding='utf-8-sig'))['local_helpers_absent']
 assert not read(REPORT/'failed-build-root-status.json')['failed_build_root_exists']
 result=dict(formal=14,gates=gates,small_file_sha_checks=checked,process_identities=len(all_identities),matched_baselines=2,matched_prior_l1_only=1,physical_order_models=2,
             per_request_stage_conservation_checked=requests,critical_instructions_checked=instructions,
             different_physical_cores_per_active_lane=True,no_residue=True,formal_wall_seconds=max(x['end'] for x in intervals)-min(x['start'] for x in intervals),resources=resources)
 save(REPORT/'final-audit.json',result);print(json.dumps(result))
if __name__=='__main__':main()
