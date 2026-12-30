"""First ROI dump only. Verify accounting against retired PIM snapshots."""
import re,json
def read(p):
    return json.loads(p.read_bytes())

def extract(d,workload):
    text=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
    vals={k:int(v) for k,v in re.findall(r'^(\S+)\s+(\d+)\s',text,re.M)}
    base='board.processor.switch.core.'
    pre=base+'mmu.research_walker.'
    w={k[len(pre):]:v for k,v in vals.items() if k.startswith(pre)}
    t={x['name']:x['tick'] for x in read(d/'fs-events.json')}
    assert len(t)==5 and t['numeric_check_complete']>t['measurement_complete']
    assert vals['simTicks']==t['measurement_complete']-t['warmup_complete']==286*vals[base+'numCycles']
    r={'cycles':vals[base+'numCycles'],'restore_tick':t['input_ready']}
    for n in ('dmaReadTxs','dmaWriteTxs','dmaReadBytes','dmaWriteBytes'):
        r[n]=vals['board.pc.south_bridge.ide.disks.IdeDisk.'+n]
        assert not r[n]
    warm=read(d/'pim-warmup.json')
    final=read(d/'pim-roi.json')
    for n in ('retired','retired_translation_requests','native_translation_faults','compute_before_accumulator_ready'):
        r[n]=final[n]-warm[n]
    assert not r['native_translation_faults'] and not r['compute_before_accumulator_ready']
    assert r['retired']=={'qwen':476160,'moe':385024,'key':5120}[workload]
    assert r['retired_translation_requests']==33*r['retired']
    assert w['matrix_4k']==32*r['retired'] and w['matrix_2m']==w['matrix_other']==0
    assert w['pf_distance']==w['pf_matrix']+w['pf_vector']+w['pf_cpu']<=w['spp_events_miss']+w['spp_events_hit']
    assert w['leaf_handoff_successes']>0
    assert w['pim_stlb_mixed_groups']==0
    r['vector_misses']=w['pim_stlb_miss_groups']-w['m_zero_stlb_misses']-w['m_gt_zero_stlb_misses']
    assert r['vector_misses']>=0
    delta=w['spp_started']-w['spp_fills']-w['spp_late_in_flight']-w['spp_unfilled']
    r['roi_residual']=delta
    assert abs(delta)<=16
    if delta or (d/'events.log').exists():
        import struct
        live=set();counts=[];bounds=[t['warmup_complete'],t['measurement_complete']]
        with (d/'events.log').open('rb') as f:
            for data in iter(lambda:f.read(48*65536),b''):
                for op,stamp,a,b,c,h in struct.iter_unpack('<6Q',data):
                    if bounds and stamp>=bounds[0]:
                        counts.append(set(live));bounds.pop(0)
                    if op==65:live.add((a,b,c))
                    if op in (88,89):live.discard((a,b,c))
        while bounds:counts.append(set(live));bounds.pop(0)
        assert len(counts[1])-len(counts[0])==delta,(counts,delta)
        assert not live.intersection(counts[1])
        r['initial_pure']=len(counts[0]);r['ending_pure']=len(counts[1])
        r['post_residual']=sum(sign*int(re.findall(r'research_walker\.'+n+r'\s+(\d+)\s',(d/'stats.txt').read_text())[-1]) for sign,n in [(1,'spp_started'),(-1,'spp_fills'),(-1,'spp_late_in_flight'),(-1,'spp_unfilled')])
        assert abs(r['post_residual'])<=16
    for n in ('m_zero_stlb_misses m_gt_zero_stlb_misses pim_stlb_miss_groups all_stlb_misses matrix_4k matrix_2m '
              'pf_distance pf_matrix pf_vector pf_cpu spp_started spp_hits spp_fills spp_late_in_flight '
              'spp_unfilled spp_queue_dropped spp_redundant spp_hits_m0 spp_hits_mgt0 stlb_mshr_full_cycles '
              'pwq_alloc_stall_cycles leaf_handoff_successes pte_reads leaf_reads').split():
        r[n]=w[n]
    for n,x in w.items():
        if n.startswith('bp_') or n in ['spp_edges','spp_queue_full','spp_candidates','spp_events_hit','spp_events_miss','leaf_wait_cycles','leaf_wait_cycles_in_pwq','demand_retries','spp_leaf_reads']:
            r[n]=x
    assert w['spp_hits']==w['spp_events_hit']
    assert w['spp_edges']==w['spp_redundant']+w['spp_candidates']+w['spp_queue_full']+w.get('bp_consumed',0)
    if 'bp_probes' in w:
        assert w['bp_badaddr']==0
        pass
        assert w['bp_probes']==sum(w['bp_'+n] for n in ['miss','granted','duplicate_grant','filtered','sent','rejected','busy'])
        r['spp_late_slot_cycles']=w['spp_late_slot_cycles']
        r['spp_late_leaf']=w['spp_late_leaf']
        r['dtlb_mshr_full_cycles']=w['dtlb_mshr_full_cycles']
        assert w['bp_ideal']==w['bp_ideal_spec']+w['bp_ideal_demand']
    r['T_leaf']=(w['leaf_wait_cycles']+w['leaf_wait_cycles_in_pwq'])/w['leaf_reads']
    raw={k:v for k,v in re.findall(r'^(\S+)\s+([\d.]+)\s',text,re.M)}
    for k in ('l2.blockedCycles::no_mshrs','l2.overallMisses::processor.switch.core.mmu.research_walker','l2.overallMisses::cache_hierarchy.pt_base_pf','llc.overallMisses::processor.switch.core.mmu.research_walker','mem_ctrl.avgRdQLen','mem_ctrl.dram.avgQLat'):
        for path,v in raw.items():
            if path.endswith('.'+k):r[k]=float(v)
    for n in ('spp_late_m0','spp_late_mgt0','spp_unused_replaced','pure_pf_slot_cycles','clean_ro_fills','pwq_full_cycles'):
        r[n]=w.get(n,0)
    return r
