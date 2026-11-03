"""Independent identities, raw-count conservation and same-placement controls."""
import hashlib
import json
from pathlib import Path
import struct
from validate_case import validate


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def rows(path):
    with path.open('rb') as f:
        while chunk:=f.read(16*8192):
            assert len(chunk)%16==0
            yield from struct.iter_unpack('<QQ',chunk)


def witnesses(path,base=None):
    original=iter(rows(base)) if base is not None else iter(())
    target=next(original,None)
    last=None
    n=kept=0
    for key in rows(path):
        assert last is None or last<key
        assert target is None or key<=target, 'original independent walker missing'
        if target==key:
            kept+=1
            target=next(original,None)
        n+=1;last=key
    assert target is None
    return dict(actual=n,protected=kept,additional=n-kept if base is not None else None,
                sha256=sha(path),baseline_sha256=sha(base) if base is not None else None)


def verify(case,model,mode,page,plan,job,spec,gate=False):
    output=read(case/'output.json');obs=read(case/'observer.json')
    s=output['summary'];m=s['measurement'];lay=s['physical_layout']
    assert lay['data_and_table_sha256']==plan['data_and_table_sha256'] and lay['data_pages']==plan['data_pages']
    assert lay['large_leaves']==(plan['large_candidates'] if page=='2m' else 0)
    assert lay['small_leaves']==plan['data_pages']-512*lay['large_leaves']
    metrics=validate(output,dict(model=model,page_count=plan['data_pages'],expected_layout_sha256=plan['layout_ids'][page]),job,mode)
    if not gate: assert {k:metrics[k] for k in spec['old_counts']}==spec['old_counts']
    assert obs['retired_pim']==job['expected_pim']
    assert obs['returns_4k']+obs['returns_2m']==metrics['pim_translation_requests']
    if page=='2m':assert obs['returns_2m']>0 and obs['ptw_terminal_l2']>0
    else:assert obs['returns_2m']==obs['ptw_terminal_l2']==0
    actual=witnesses(case/'walks.bin',case.parent/'baseline/walks.bin' if mode=='resident' else None)
    assert actual['actual']==obs['walks']==metrics['independent_pim_walks']
    assert actual['protected']==obs['protected_walks']
    streams=obs['strides']
    for r in streams:
        h=r['hist']
        assert sum(count for _,_,count in h['delta_4k'])==h['events']-1
        if page=='4k': assert not h['delta_2m_between_large_leaves']
    assert sum(x['hist']['events'] for x in streams if x['independent'])==obs['walks']
    assert sum(x['hist']['events'] for x in streams if not x['independent'])==metrics['pim_l1_effective_misses']
    return dict(metrics=metrics,retired_total=s['retired'],whole_cycles=s['cycles'],
                data_and_table_sha256=lay['data_and_table_sha256'],layout=lay,
                witness=actual,fast=obs['fast'],physical_order=obs['physical_order'],returns_2m=obs['returns_2m'],
                returns_4k=obs['returns_4k'],ptw_terminal_l2=obs['ptw_terminal_l2'],
                forced_l1=obs['forced_l1'],forced_stlb=obs['forced_stlb'],
                avoided_merge=obs['avoided_merge'],timing=m['pim_critical_subaddress'],
                evidence={p:sha(case/p) for p in ('output.json','observer.json','walks.bin')})
