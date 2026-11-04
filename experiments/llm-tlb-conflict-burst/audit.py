"""Independent, bounded evidence checks; no re-reading historical large inputs."""
import hashlib
import json
from pathlib import Path
from validate_case import validate

FIELDS=['requests','first_demand','pending_demand','after_l1_evict','after_stlb_evict','l1_miss','stlb_probes','stlb_hits','walks','first_walk','rewalk','merged','request_cycles','before_walk_cycles','walk_cycles','pte_transactions','pte_dram','pte_references','instructions','translation_span','translation_only_wait','joint_wait']
MODES=('base','fa64','fa256','xor8')
def read(p):return json.loads(Path(p).read_bytes())
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def save(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix('.writing');t.write_text(json.dumps(x,indent=1,allow_nan=False)+'\n',encoding='utf8');t.replace(p)
def config_mmu(source,mode):
    if mode in ('fa64','fa256'):
        n=64 if mode=='fa64' else 256
        for key,a,b in [('l1_entries',64,n),('l1_ways',4,n)]:
            old=f'{key} {a}\n';assert source.count(old)==1
            source=source.replace(old,f'{key} {b}\n')
    return source
def verify(folder,model,mode,spec,reference,gate=False):
    f=Path(folder);out=read(f/'output.json');s=out['summary'];m=s['measurement']
    job=spec['job']
    metrics=validate(out,dict(model=model,page_count=spec['pages']),job,'baseline')
    assert metrics['layout_sha256']==spec['layout']
    assert metrics['prefetch_issued']==0
    assert read(f/'config.json')==reference['config']
    assert (f/'mmu.cfg').read_text()==config_mmu(reference['mmu'],mode)
    if not gate:
        for k in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
            assert metrics[k]==reference['metrics'][k],(k,metrics[k],reference['metrics'][k])
        if mode=='base':
            assert m==reference['measurement'] and s['cycles']==reference['whole_cycles'],'baseline changed'
    obs=read(f/'observer.json');assert obs['retired_pim']==metrics['pim_instructions']
    rows=obs['rows'];assert all(len(r)==len(FIELDS)+3 for r in rows)
    sums={role:{k:sum(r[i+3] for r in rows if r[2]==role) for i,k in enumerate(FIELDS)} for role in range(4)}
    a,b=sums[1],sums[2]
    assert a['requests']+b['requests']==metrics['pim_translation_requests']
    assert a['walks']+b['walks']==metrics['independent_pim_walks']
    assert a['l1_miss']+b['l1_miss']==metrics['pim_l1_tag_misses']
    assert sums[3]['instructions']==metrics['pim_instructions']
    owners=m['translation_accounting']['by_owner']
    assert a['stlb_probes']+b['stlb_probes']==sum(owners[r]['stlb']['tag_lookups'] for r in ('pim_matrix','pim_vector','pim_other'))
    assert all(v['first_walk']+v['rewalk']==v['walks'] for v in sums.values())
    return dict(model=model,mode=mode,metrics=metrics,counts=sums,measurement_sha256=digest(m),
                physical_order=obs['physical_order'],fields=FIELDS,
                all_pte_dram=sum(x['pte_transactions']['dram'] for x in owners.values()))
