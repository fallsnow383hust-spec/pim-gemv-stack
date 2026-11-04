"""Summarize measured controls and exact final-page timing, not sum-of-waits speedups."""
from client import REPORT,read,save
from audit import MODES,STAGES
def avg(d):return d['sum']/d['count'] if d['count'] else 0
def main():
 rows=[]
 for model in ('smollm17','qwen7b'):
  base=read(REPORT/(model+'-reference.json'))['metrics']['cycles'];previous=base
  for mode in MODES:
   f=REPORT/'accepted'/(model+'-'+mode+'.json')
   if not f.exists():continue
   a=read(f);m=read(REPORT/'raw'/(model+'-'+mode)/'output.json')['summary']['measurement'];o=a['observer'];c=o['selected'][0];mm=m['mmu']
   row=dict(model=model,mode=mode,cycles=a['metrics']['cycles'],save_vs_base_pct=(1-a['metrics']['cycles']/base)*100,save_vs_previous_pct=(1-a['metrics']['cycles']/previous)*100,
    critical_count=c['count'],critical_stage_avg={s:c['sum'][i]/c['count'] for i,s in enumerate(STAGES)},critical_stage_p95=dict(zip(STAGES,c['p95'])),
    critical_path_counts=dict(zip(['l1','stlb','walk','other'],[x['count'] for x in o['selected'][1:]])),
    critical_capacity_avg=dict(l1=c['capacity'][0]/c['count'],stlb=c['capacity'][1]/c['count']),tied_instructions=o['tied_instructions'],critical_merged=c['merged'],
    queue_full_cycles={k:mm[k] for k in ['l1_mshr_full_cycles','stlb_mshr_full_cycles','ptw_queue_full_cycles','pte_memory_full_cycles']},
    ptw_admission=mm['ptw_admission_wait_cycles'],walker_queue=mm['ptw_queue_wait_cycles'],walk_service=mm['walk_service_cycles'],
    stage_operation_cycles=m['rootcause']['operation_stage_cycles']['pim'],pim_mshr_waits=m['stage522']['mshr_waits']['pim'],
    rob_head_translation_cycles=m['stage522']['translation_blocked_rob_head_cycles_cpu_pim'],cycle_partition=m['cycle_partition'],
    independent_pim_walks=a['metrics']['independent_pim_walks'],pte_by_service=o['pte_by_service'],seconds=a['seconds'])
   rows.append(row);previous=row['cycles']
 resources=[]
 p=REPORT/'raw/resources.jsonl'
 if p.exists():resources=[__import__('json').loads(x) for x in p.read_text().splitlines()]
 summary=dict(rows=rows,formal_accepted=len(rows),resource_samples=len(resources))
 if resources:
  assert all(x['rss']+x['ram']<8*(1<<30) and x['ram']<512*(1<<20) and x['available']>=32*(1<<30) and x['swap']==0 for x in resources)
  summary['resources']=dict(samples=len(resources),rss_plus_ram_max=max(x['rss']+x['ram'] for x in resources),ram_max=max(x['ram'] for x in resources),available_min=min(x['available'] for x in resources),concurrent_max=max(len(x['active']) for x in resources),swap=0)
 save(REPORT/'summary.json',summary)
 print('model mode cycles saved% final-page L1wait STwait walkerwait PTEissue PTEpending')
 for r in rows:
  c=r['critical_stage_avg'];print(r['model'],r['mode'],r['cycles'],round(r['save_vs_base_pct'],4),*[round(c[k],3) for k in ['l1_mshr_wait','stlb_mshr_wait','walker_wait','pte_issue_wait','pte_pending']])
if __name__=='__main__':main()
