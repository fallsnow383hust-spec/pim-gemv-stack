"""Count conservation and metrics, shared by remote gate and local verification."""
import math

def need(ok,message):
    if not ok:raise ValueError(message)

def validate(output,settings,job,case):
    s=output['summary'];m=s['measurement'];n=job['end']-job['begin'];p=job['expected_pim']
    need(s['status']=='passed','simulator failed')
    need(s['stage522']['pim_address_mode']=='full_pages','wrong address model')
    need(s['instructions']==s['retired']==job['end']-job['warmup_begin'],'total retirement mismatch')
    need(m['retired']==m['instructions']==n,'measured retirement mismatch')
    need(m['warmup_instructions']==job['begin']-job['warmup_begin'],'warmup mismatch')
    need(m['pim_instructions']==m['pim_isa']['completed']==p,'PIM instruction count mismatch')
    need(m['cpu_instructions']==n-p,'CPU instruction count mismatch')
    need(s['physical_layout']['data_pages']==settings['page_count'],'global page inventory mismatch')
    if 'expected_layout_sha256' in settings:
        need(s['physical_layout']['layout_sha256']==settings['expected_layout_sha256'],'changed paired layout')
    elif settings['model']=='smollm17':
        need(s['physical_layout']['layout_sha256']=='29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8','changed 1.7B layout')
    for part in (s,m):
        need(part['translation_requests']==part['translation_responses'],'unbalanced translations')
        need(part['data_requests']==part['data_responses'],'unbalanced data')
        need(sum(part['cycle_partition'].values())==part['cycles'],'cycle partition mismatch')
    b=s['bounded_backend']['measurement_counters']
    need(b['accepted']==b['started']==b['completed']==p,'PIM backend completion mismatch')
    need(sum(b['group_started'])==sum(b['group_completed'])==p,'group conservation')
    need(b['returned_bytes']==sum(b['lane_returned_bytes'])==128*p,'128 B return conservation')
    need(b['compute_service']==96*p,'compute assumption changed')
    a=m['translation_accounting'];o=a['by_owner']
    need(a['retired_architectural_instructions']==n,'MPKI denominator mismatch')
    for owner in o.values():
        need(owner['requests']==owner['completed'],'owner conservation')
        for level in ('l1','stlb'):
            t=owner[level]
            need(t['tag_hits']+t['tag_misses']==t['tag_lookups'],'tag conservation')
            need(t['effective_hits']+t['effective_misses']==t['probes'],'effective conservation')
    pim=[o[k] for k in ('pim_matrix','pim_vector','pim_other')]
    walks=sum(x['completed_walks'] for x in pim);walk_cycles=sum(x['walk_cycles'] for x in pim)
    if case in ('pim_l1','pim_stlb'):
        need(m['stage524']['tlb_normal_lookup'] and walks==0,'Oracle does not eliminate timed PIM walks')
    pf=m['prefetch']
    need(sum(pf['outcomes'].values())==pf['audited'],'prefetch outcome conservation')
    need(sum(pf['issued_by_trigger'].values())==pf['issued']<=pf['audited'],'prefetch issue conservation')
    need(pf['outcomes']['timely']+pf['outcomes']['late']<=pf['issued'],'prefetch usefulness conservation')
    if case=='pc_role_stride':need(pf['policy']=='pc_role_stride' and pf['scope']=='pim','prefetch scope changed')
    row=dict(model=settings['model'],unit=job['unit'],warmup_layers=job.get('warmup_layers'),case=case,
             cycles=m['cycles'],retired=n,pim_instructions=p,ipc=n/m['cycles'],
             layout_sha256=s['physical_layout']['layout_sha256'],
             pim_translation_requests=sum(x['requests'] for x in pim),
             cpu_translation_requests=o['cpu']['requests'],
             independent_pim_walks=walks,walk_cycles=walk_cycles,
             mean_walk_cycles=walk_cycles/walks if walks else None,
             merged_pim_waiters=sum(x['merged'] for x in pim),
             merged_pim_walk_path=sum(x['merged_walk_path'] for x in pim),
             prefetch_issued=pf['issued'],prefetch_outcomes=pf['outcomes'],
             prefetch_completed_walks=o['prefetch']['completed_walks'])
    for level in ('l1','stlb'):
        for kind in ('tag_misses','effective_misses'):
            value=sum(x[level][kind] for x in pim)
            row[f'pim_{level}_{kind}']=value;row[f'pim_{level}_{kind}_mpki']=1000*value/n
    for key in ('pte_references','pte_transactions'):
        row[key]={level:sum(x[key][level] for x in pim) for level in pim[0][key]}
    return row
