"""Five-level paired-input and Oracle validation, on top of frozen conservation checks."""
from validate_base import validate as base_validate, need


def validate(output, settings, job, mode, baseline=None):
    s=output['summary']; m=s['measurement']; layout=s['physical_layout']
    need(layout['page_table_levels']==5,'not a five-level layout')
    need(layout['virtual_address_scope']=='lower_canonical_57bit','wrong address width')
    # A freshly generated baseline establishes this model's new layout; the old
    # 1.7B layout constant in the historical validator is deliberately not reused.
    local=dict(settings,expected_layout_sha256=layout['layout_sha256'])
    if baseline is not None:
        need(layout['layout_sha256']==baseline['layout_sha256'],'new paired layout mismatch')
        local['expected_layout_sha256']=baseline['layout_sha256']
    metrics=base_validate(output,local,job,mode)
    need(m['prefetch']['policy']=='none' and metrics['prefetch_issued']==0,'unexpected prefetcher')
    for group in (s['mmu']['psc']['all'], m['mmu']['psc']['all']):
        need(set(group['levels'])=={'pml5','pml4','pdp','pd'},'missing PWC level')
        need(sum(group['deepest_hits'].values())==group['any_hits'],'PWC deepest-hit conservation')
        need(group['any_hits']+group['all_misses']==group['queries'],'PWC query conservation')
    refs=metrics['pte_references']
    if mode.startswith('pte_'):
        target=mode[4:]
        forbidden={'l1d':('l2','llc','dram'),'l2':('llc','dram'),'llc':('dram',)}[target]
        need(all(refs[k]==0 for k in forbidden),'PTE escaped the Oracle target')
        need(refs['legacy_timer_oracle']==0,'legacy fixed-latency Oracle used')
        need(m['stage524']['pte_cache_hit']==target,'wrong PTE Oracle target')
    if mode=='pim_pwc':
        need(s.get('pim_perfect_pwc_counterfactual') is True,'PWC Oracle flag absent')
    return metrics
