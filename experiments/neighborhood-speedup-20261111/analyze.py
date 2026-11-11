"""Independently validate complete paired summaries and calculate the ROI ratio."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path.insert(0,str(ROOT/'reports/four-route-resume-20261108/thirtytwo'))
from validate_case import validate
evidence=json.loads((OUT/'evidence/final.json').read_text());files=evidence['json_files'];formal=files['formal-result.json'];assert formal['accepted']
settings=json.loads((OUT/'settings.json').read_text());job=json.loads((OUT/'job.json').read_text());rows=[]
for mode in ['baseline','neighborhood']:
 output=files['formal-'+mode+'/output.json'];s=output['summary'];m=s['measurement']
 metrics=validate(output,settings,job,'baseline')
 assert s['mmu_final_occupancy']==[0]*5
 assert s['neighborhood']['enabled']==(mode=='neighborhood')
 assert m['cycles']==next(row['metrics']['cycles'] for row in formal['cases'] if row['name']==mode)
 hierarchy=m['memory_hierarchy'];mmu=m['mmu']
 row=dict(mode=mode,cycles=m['cycles'],retired=m['retired'],pim=m['pim_instructions'],
  walker_starts=mmu['walks'],logical_pte_reads=mmu['pte_references'],mmu_line_transactions=mmu['memory_transactions'],
  active_walk_line_merges=mmu['memory_line_merges'],pte_llc_misses=hierarchy['llc']['translation_misses'],
  total_dram_read_requests=hierarchy['dram_read_row_hits']+hierarchy['dram_read_row_misses'],
  walker_occupancy_sum=mmu['walker_occupancy_sum'],mean_active_walkers=mmu['walker_occupancy_sum']/m['cycles'],
  walker_busy_cycles=mmu['walker_busy_cycles'],walker_saturated_cycles=mmu['walker_saturated_cycles'],
  ptw_queue_wait=mmu['ptw_queue_wait_cycles'],pte_memory_full_cycles=mmu['pte_memory_full_cycles'],
  l1_mshr_full_cycles=mmu['l1_mshr_full_cycles'],stlb_mshr_full_cycles=mmu['stlb_mshr_full_cycles'],
  translation_head_cycles=m['cycle_partition'].get('translation',0),cycle_partition=m['cycle_partition'],
  neighborhood=m['neighborhood'],neighborhood_whole_run_peaks={k:s['neighborhood'][k] for k in ['candidates_peak','scan_jobs_peak']},
  validated_existing_accounting=metrics)
 rows.append(row)
b,n=rows;speedup=b['cycles']/n['cycles'];reduction=(b['cycles']-n['cycles'])/b['cycles'];assert speedup==formal['speedup']
result=dict(accepted=True,scope='ChampSim four-level original 32B layer-001/warm1 only; shared CPU/PIM neighborhood; no whole-model extrapolation',
 formal_experiments=2,baseline_cycles=b['cycles'],neighborhood_cycles=n['cycles'],speedup=speedup,cycle_reduction_fraction=reduction,
 resources=dict(l1_dtlb_mshrs=8,stlb_mshrs=16,ptw_pending=4,walkers=4,scan_width=1,scan_latency=1),
 input_plain_sha256=files['input-receipt.json']['plain_sha256'],binary=files['build-result.json']['binary'],
 layout_sha256=settings['expected_layout_sha256'],measurement_instructions=8094371,measurement_pim=476160,
 warmup_instructions=19027196,rows=rows,host_resources=formal['resources'],
 limits=['matrix/vector data supply remains the established idealized PIM model',
 'MMU line transactions and LLC PTE misses are not interchangeable with DRAM reads',
 'queue wait samples count actual walker allocations; follower bypass changes that cohort',
 'walker_occupancy_sum includes the model walker lifetime; not a native demand-load-only PMU event',
 'slot_stalls has no independent instrumentation in the prototype; use pte_memory_full_cycles',
 'candidate peaks are whole-run peaks, not differenced measurement peaks'])
destination=OUT/'RESULTS.json';assert not destination.exists();destination.write_text(json.dumps(result,indent=2)+'\n')
paths=['RESULTS.json','evidence/final.json','source-manifest.json','runner-integration.patch','input-receipt.json']
(OUT/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256((OUT/name).read_bytes()).hexdigest()+'  '+name+'\n' for name in paths),encoding='ascii')
print(json.dumps({k:v for k,v in result.items() if k not in ['rows','limits']},indent=2))
for row in rows:print(json.dumps({k:row[k] for k in ['mode','cycles','walker_starts','logical_pte_reads','mmu_line_transactions','pte_llc_misses','total_dram_read_requests','translation_head_cycles','neighborhood']},indent=2))
