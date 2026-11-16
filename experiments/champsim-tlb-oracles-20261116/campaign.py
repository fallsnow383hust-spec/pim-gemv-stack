"""Run the two four-level 32B Oracle treatments in the approved RAM workspace."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import traceback

from ram_workspace import WORK, SERVER, PREVIOUS, GIB, available_memory, check, enter, monitored, read, save, timestamp
from build_gates import BIN, OLD_BIN, OLD_SHA, PIPE, PIPE_SHA, sha

sys.path.append(str(SERVER/'itlb32b-official5-20261115-v1'))
from formal import INPUT_SHA, TRACE, accepted_metrics, verify_memory_balance

CASES = ('mshr-release','all-hit')


def inspect_output(path, name, reference, *, formal):
    s = read(path)['summary']; m = s['measurement']; total = s['mmu']; q = m['mmu']
    check(s == json.loads((path.parent/'sim.log').read_text().splitlines()[-1]), 'final stdout and JSON disagree')
    combo = name == 'mshr-release'
    res = dict(l1_mshrs=1088 if combo else 8,stlb_mshrs=1088 if combo else 16,pending_queue=4,walkers=4,page_table_levels=4)
    check(s['status']=='passed' and s['mmu_resources']==res and s['mmu_final_occupancy']==[0]*5, 'configuration or drain')
    check(s['instruction_translation']['itlb_mshrs']==4 and s['instruction_translation']['final_itlb_mshrs']==0, 'ITLB')
    if formal:
        accepted_metrics(s, 'baseline', resources=res, expect_pte=combo)
    else:
        check(m['warmup_instructions']==512 and m['retired']==15872, 'pilot window')
        verify_memory_balance(s, expect_pte=combo)
    layout=s['physical_layout']; ref=reference['measurement']
    for k in ('layout_sha256','inventory_sha256','instruction_pages','data_pages','page_table_levels'):
        check(layout[k]==reference['physical_layout'][k], 'layout or page inventory changed: '+k)
    for k in ('retired','pim_instructions','data_requests','translation_requests'):
        check(m[k]==ref[k], 'measurement work mismatch: '+k)
    for w in (s,m):
        t=w['mmu']; f=w['instruction_translation']; a=w['translation_accounting']['by_owner']
        check(w['translation_requests']==w['translation_responses'] and w['data_requests']==w['data_responses'], 'unbalanced data')
        check(f['requests']==f['completed']==f['hits']+f['misses'] and f['requests']>0, 'unbalanced fetch')
        check(not w['neighborhood']['enabled'] and w['prefetch']['issued']==0, 'unexpected mechanism')
        check(t['leaf_wait']['release_on_accept']==combo, 'wrong release mode')
        if combo:
            check(t['l1_mshr_full_cycles']==t['stlb_mshr_full_cycles']==0, 'capacity still bound')
            check(t['walks']>0 and t['pte_references']>=t['walks'] and t['memory_transactions']>0, 'real translation path')
            check(t['leaf_wait']['release_count']==t['leaf_wait']['release_completed']>0, 'release balance')
        else:
            check(s.get('all_demand_l1_hit') and f['hits']==f['requests'] and f['walks']==0, 'instruction Oracle')
            check(t['walks']==t['pte_references']==t['memory_transactions']==t['leaf_wait']['release_count']==0, 'unexpected downstream traffic')
            for owner in a.values():
                hit=owner['l1'];check(hit['effective_hits']==hit['probes']==hit['tag_lookups']==owner['requests']==owner['completed'] and
                      hit['oracle_bypasses']==0 and owner['stlb']['probes']==0,'normal L1 port and effective hit coverage')
            check(all(a[k]['l1']['effective_hits']>0 for k in ('cpu','pim_matrix','pim_vector')), 'missing demand class')
    if combo:
        check(total['peak_l1_mshrs']<1088 and total['peak_stlb_mshrs']<1088, 'slot upper bound')
    else:
        check(total['peak_l1_mshrs']==total['peak_stlb_mshrs']==s['instruction_translation']['peak_itlb_mshrs']==0, 'all-hit allocated MSHR')
    owners=m['translation_accounting']['by_owner']
    return dict(cycles=m['cycles'],cycles_saved=ref['cycles']-m['cycles'],speedup=ref['cycles']/m['cycles'],
                retired=m['retired'],pim=m['pim_instructions'],output_sha256=sha(path),
                layout_sha256=layout['layout_sha256'],inventory_sha256=layout['inventory_sha256'],
                walks=q['walks'],pte_refs=q['pte_references'],pte_lines=q['memory_transactions'],
                dtlb_full=q['l1_mshr_full_cycles'],stlb_full=q['stlb_mshr_full_cycles'],
                peak_dtlb_full_run=total['peak_l1_mshrs'],peak_stlb_full_run=total['peak_stlb_mshrs'],
                peak_itlb_full_run=s['instruction_translation']['peak_itlb_mshrs'],release_count=q['leaf_wait']['release_count'],
                walk_queue_avg=q['ptw_queue_wait_cycles']['avg'],pte_slots_blocked=q['pte_memory_full_cycles'],ifetch=m['instruction_translation'],
                effective_l1={k:v['l1']['effective_hits'] for k,v in owners.items()},l1_probes={k:v['l1']['probes'] for k,v in owners.items()})


def main(names):
    cg=enter('pim-tlb-oracles-formal-20261116')
    previous=read(PREVIOUS/'formal4/result.json')
    base=PREVIOUS/'formal4/original-hold/output.json'
    check(previous['status']=='completed' and sha(base)==previous['cases']['original-hold']['metrics']['output_sha256'], 'control receipt')
    ref=read(base)['summary']
    check(previous['input_sha256']==INPUT_SHA and previous['binary_sha256']==sha(OLD_BIN)==OLD_SHA and sha(PIPE)==PIPE_SHA, 'frozen inputs')
    def trace_identity():
        st=TRACE.stat(); return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns]
    check(trace_identity()==previous['trace_identity'], 'accepted trace identity changed')
    receipt=WORK/'formal.json'; state=WORK/'state.json'
    data=read(receipt) if receipt.exists() else dict(start=timestamp(),cases={},baseline_cycles=ref['measurement']['cycles'],
        baseline_output_sha256=sha(base),input_sha256=INPUT_SHA,trace_identity=trace_identity(),pipeline_sha256=PIPE_SHA,
        storage='tmpfs; Landlock persistent paths read-only',minimum_start_mem_gib=50,minimum_run_mem_gib=32)
    gates=read(WORK/'gates.json');check(gates['status']=='passed' and gates['binary_sha256']==sha(BIN), 'build or small pilot')
    for name in names:
        if name in data['cases']:
            check(sha(WORK/name/'output.json')==data['cases'][name]['metrics']['output_sha256'], 'accepted output changed');continue
        while available_memory()<50*GIB:
            save(state,dict(status='waiting_memory',case=name,time=timestamp(),mem_available=available_memory()));time.sleep(5)
        check(trace_identity()==previous['trace_identity'], 'trace changed before case')
        case = WORK/name; case.mkdir(); exe=OLD_BIN if name=='mshr-release' else BIN; cfg=WORK/(name+'.cfg')
        env=dict(os.environ,PIM_HOST_INSTRUCTION_LIMIT='27121567',PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0')
        output=case/'output.json'
        run=monitored(['taskset','-c','6',exe,PIPE,cfg,TRACE,output],case/'sim.log',cg,env=env,state=state,label=name)
        metrics=inspect_output(output,name,ref,formal=True)
        data['cases'][name]=dict(metrics=metrics,runtime=run,binary_sha256=sha(exe),cfg_sha256=sha(cfg))
        data['status']='completed' if len(data['cases'])==len(CASES) else 'partial'; save(receipt,data)
    save(state,dict(status=data['status'],time=timestamp(),accepted=list(data['cases'])))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('cases',nargs='*');args=p.parse_args()
    if any(x not in CASES for x in args.cases):p.error('unknown case')
    try:main(args.cases or CASES)
    except Exception:
        save(WORK/'formal-failure.json',dict(time=timestamp(),error=traceback.format_exc()));raise
