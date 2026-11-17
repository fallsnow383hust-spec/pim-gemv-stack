"""ChampSim PTW capacity counterfactuals. Service widths and the cache/DRAM path stay timed."""
import hashlib
from pathlib import Path

BOUND=1088
CONTROL='mshr-release'
CASES=('walkers','walkers-queue','walkers-queue-pte')
# (active walkers, pending requests, unique outstanding physical PTE lines)
CAPACITIES={CONTROL:(4,4,4),'walkers':(BOUND,4,4),'walkers-queue':(BOUND,BOUND,4),
            'walkers-queue-pte':(BOUND,BOUND,BOUND)}
CONTROL_SHA='16dc6aac95d19d5791714b71db1f5daf0a393da5175355e99ae5bdb8a527197d'


def require(condition, detail):
    if not condition:raise ValueError(detail)


def config_bytes(control,variant):
    require(hashlib.sha256(control).hexdigest()==CONTROL_SHA,'changed MSHR+release reference')
    fields=dict(line.split() for line in control.decode('ascii').splitlines() if line.strip())
    before=dict(fields)
    values=CAPACITIES[variant]
    for key,val in zip(('walkers','ptw_queue_entries','memory_slots'),values):
        fields[key]=str(val)
    require(all(fields[k]==v for k,v in {'l1_mshrs':'1088','stlb_mshrs':'1088','itlb_mshrs':'4',
            'ingress':'1088','walk_ports':'1','memory_ports':'1','fill_ports':'1',
            'l1_latency':'1','stlb_latency':'8','pwc_leaf_wait_release':'1','merge_memory_lines':'1'}.items()),
            'wrong reference mechanism or bandwidth')
    require({k for k in fields if before[k]!=fields[k]}<= {'walkers','ptw_queue_entries','memory_slots'},
            'unrelated configuration change')
    return ''.join(f'{k} {v}\n' for k,v in fields.items()).encode('ascii')


def write_config(control,variant,directory):
    content=config_bytes(control.read_bytes(),variant)
    path=directory/(variant+'.cfg')
    if path.exists():
        require(path.read_bytes()==content,'existing config differs: '+variant)
    else:
        with path.open('xb') as dst:dst.write(content)
    return path


def metrics(summary,reference,variant):
    walkers,queue,slots=CAPACITIES[variant]
    require(summary['status']=='passed' and summary['mmu_resources']==dict(l1_mshrs=BOUND,stlb_mshrs=BOUND,
            pending_queue=queue,walkers=walkers,page_table_levels=4),'executed wrong MMU capacity')
    require(summary['physical_layout']==reference['physical_layout'] and
            summary['bounded_backend']['config']==reference['bounded_backend']['config'],'layout/PIM mismatch')
    require(not summary.get('all_demand_l1_hit') and not summary.get('pim_perfect_l1_counterfactual')
            and not summary['ideal_translation_oracle'] and not summary['perfect_l1_counterfactual'],'unexpected hit Oracle')
    require(summary['instruction_translation']['itlb_mshrs']==4 and
            summary['mmu_final_occupancy']==[0]*5 and summary['instruction_translation']['final_itlb_mshrs']==0,'ITLB or final occupancy')
    measurement=summary['measurement'];base=reference['measurement']
    for k in ('retired','pim_instructions','warmup_instructions'):
        require(measurement[k]==base[k],'work mismatch: '+k)
    peak=summary['mmu']
    for name,limit in [('peak_walkers',walkers),('peak_ptw_queue',queue),('peak_memory',slots),
                       ('peak_l1_mshrs',BOUND),('peak_stlb_mshrs',BOUND)]:
        require(peak[name]<=limit,'occupancy exceeds configured capacity')
    for interval in (summary,measurement):
        mmu=interval['mmu'];leaf=mmu['leaf_wait'];itlb=interval['instruction_translation']
        require(leaf['release_on_accept'] and leaf['release_count']==leaf['release_completed'],'incorrect detached-leaf scope or drain')
        require(mmu['l1_mshr_full_cycles']==mmu['stlb_mshr_full_cycles']==0,'data MSHR oracle capacity binding')
        require(itlb['requests']==itlb['completed']==itlb['hits']+itlb['misses'] and itlb['requests']>0,'lost fetch translations')
        require(interval['translation_requests']==interval['translation_responses'] and
                interval['data_requests']==interval['data_responses'],'unbalanced requests')
        require(not interval['neighborhood']['enabled'] and interval['prefetch']['issued']==0,'unexpected mechanism enabled')
        if walkers==BOUND: require(leaf['full_with_queue_cycles']==0,'walker capacity Oracle still blocked')
        if queue==BOUND: require(mmu['ptw_queue_full_cycles']==0,'pending queue Oracle still blocked')
        if slots==BOUND: require(mmu['pte_memory_full_cycles']==0,'PTE-line capacity Oracle still blocked')
    hierarchy=summary['memory_hierarchy']
    require(hierarchy['pte_issued']==hierarchy['pte_completed']>0,'real PTE reads missing or unbalanced')
    m=measurement['mmu']
    return dict(cycles=measurement['cycles'],control_cycles=base['cycles'],speedup_vs_mshr_release=base['cycles']/measurement['cycles'],
                peaks={k:peak[k] for k in ('peak_l1_mshrs','peak_stlb_mshrs','peak_ptw_queue','peak_walkers','peak_memory')},
                walks=m['walks'],queue_admission=m['ptw_admission_wait_cycles'],wait_for_walker=m['ptw_queue_wait_cycles'],
                queue_full_cycles=m['ptw_queue_full_cycles'],walker_full_with_queue_cycles=m['leaf_wait']['full_with_queue_cycles'],
                pte_full_cycles=m['pte_memory_full_cycles'],pte_lines=m['memory_transactions'],
                pte_line_merges=m['memory_line_merges'],cache_issue_rejections=m['memory_port_rejections'],
                pte_latency=measurement['memory_hierarchy']['pte_latency_cycles'],releases=m['leaf_wait']['release_count'],
                dtlb_full_cycles=m['l1_mshr_full_cycles'],stlb_full_cycles=m['stlb_mshr_full_cycles'])
