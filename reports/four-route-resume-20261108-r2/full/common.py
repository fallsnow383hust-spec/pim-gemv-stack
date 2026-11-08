"""Frozen whole-decode case definitions and independent result validation."""
import copy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if (HERE.parent/'stage541-layer-sampling').exists():
    sys.path.append(str(HERE.parent/'stage541-layer-sampling'))
from validate_case import validate

ROOT_NAME = 'pim-llm-full-matrix-20261104-v1'
REMOTE_ROOT = '/dev/shm/' + ROOT_NAME
MODELS = ('smollm17', 'qwen7b')
QUEUE = {
    'l16': dict(l1_mshrs=16),
    's16': dict(l1_mshrs=16, stlb_mshrs=16),
    'w16': dict(l1_mshrs=16, stlb_mshrs=16, walkers=16),
    'mem16': dict(l1_mshrs=16, stlb_mshrs=16, walkers=16, memory_slots=16),
    'io4': dict(l1_mshrs=16, stlb_mshrs=16, walkers=16, memory_slots=16, memory_ports=4, fill_ports=4),
}
QUEUE['pte4'] = dict(QUEUE['io4'])


def read(path): return json.loads(Path(path).read_bytes())


def save(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.writing')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False)+'\n', encoding='utf8')
    tmp.replace(path)


def sha(path):
    with Path(path).open('rb') as src: return hashlib.file_digest(src, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def modes(expanded=False):
    rows = []
    def add(name, group, mmu=None, pim=None, pf=None, observe=False):
        rows.append(dict(name=name, group=group, mmu=mmu or {}, pim=pim or {}, pf=pf or {}, observe=observe))
    add('pwc', 'oracle', pim=dict(pim_perfect_pwc=True))
    for level, latency in [('l1d', 4), ('l2', 14), ('llc', 40)]:
        add('pte_' + level, 'oracle', pim=dict(pim_pte_cache_hit=level, pim_all_pte_hit_latency=latency))
    for name, changes in QUEUE.items():
        add(name, 'parallelism', mmu=changes, observe=True,
            pim=dict(pim_all_pte_hit='l1d', pim_all_pte_hit_latency=4) if name=='pte4' else {})
    add('walker16', 'parallelism', mmu=dict(walkers=16), observe=True)
    add('mshr1088', 'parallelism', mmu=dict(l1_mshrs=1088), observe=True)
    for l1, stlb in [(128,1536),(64,3072),(128,3072),(256,1536),(64,6144),(256,6144)]:
        add(f'tlb{l1}_{stlb}', 'capacity', mmu=dict(l1_entries=l1, stlb_entries=stlb))
    for n in (64,256): add(f'fa{n}', 'conflict', mmu=dict(l1_entries=n, l1_ways=n))
    add('xor8', 'conflict')
    for slots in (4,16,1088):
        add(f'walk4_m{slots}', 'prefetch', mmu=dict(l1_mshrs=slots), pf=dict(policy='walk_delta', distance=4))
    for policy in ('pc_stride', 'markov_top1', 'ghb_pcdc'):
        add(policy+'_m4', 'prefetch', pf=dict(policy=policy, distance=1))
    if expanded:
        policies = {'next1':('next_page',1),'role1':('pc_role_stride',1),'role4':('pc_role_stride',4),
                    'atp':('atp',1),'sbfp':('sbfp',1),'walk1':('walk_delta',1),
                    'walk4_guard':('walk_delta_guard',4),'pc_stride':('pc_stride',1),
                    'markov_top1':('markov_top1',1),'ghb_pcdc':('ghb_pcdc',1)}
        for slots in (4,16,1088):
            for label,(policy,distance) in policies.items():
                name=f'{label}_m{slots}'
                if name in {r['name'] for r in rows} or (label=='role4' and slots==4): continue
                add(name,'prefetch',mmu=dict(l1_mshrs=slots),pf=dict(policy=policy,distance=distance))
    assert len({r['name'] for r in rows})==len(rows)
    return rows


BASE = dict(name='base',group='gate',mmu={},pim={},pf={},observe=False)


def configs(reference, mode):
    cfg=copy.deepcopy(reference['config']);cfg['pim'].update(mode['pim'])
    cfg['translation_prefetch'].update(mode['pf'])
    mmu=reference['mmu']
    for key,val in mode['mmu'].items():
        lines=[s for s in mmu.splitlines() if s.startswith(key+' ')]
        assert len(lines)==1, key
        mmu=mmu.replace(lines[0]+'\n', f'{key} {val}\n')
    return cfg,mmu


def verify(folder, model, mode, spec, reference, gate=False):
    folder=Path(folder); out=read(folder/'output.json'); summary=out['summary']; measured=summary['measurement']
    cfg,mmu=configs(reference,mode)
    assert read(folder/'config.json')==cfg
    assert (folder/'mmu.cfg').read_text()==mmu
    metrics=validate(out,dict(model=model,page_count=spec['pages'],expected_layout_sha256=spec['layout']),spec['job'],cfg['translation_prefetch']['policy'])
    assert metrics['layout_sha256']==spec['layout']
    physical=read(folder/'physical.json')
    assert physical['pim']==metrics['pim_instructions'] and physical['pages']==metrics['pim_translation_requests']
    if not gate:
        if spec.get('require_exit_receipt'):
            exits=read(folder/'exit.json');launch=read(folder/'launch.json')
            assert exits['method']=='direct-child-wait' and exits['sim']==exits['producer']==0
            assert exits['utc']>=launch['utc'] and exits['parent']>0
            for role in ('sim','producer'):assert exits[role+'_identity']==launch[role]
        for key in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
            assert metrics[key]==reference['metrics'][key],key
        producer=read(folder/'producer.json')
        assert producer['normalized_plain_sha256']==spec['normalized_sha256']
        assert producer['counts']==spec['input_counts'] and producer['source_identity']==spec['source_identity']
        if mode['name']=='pwc' and 'previous_pwc' in spec:
            old=spec['previous_pwc']
            assert digest(measured)==old['measurement_sha256'] and physical['hash']==old['physical_order']
    if not mode['pf']: assert metrics['prefetch_issued']==0
    if mode['name']=='mshr1088': assert measured['mmu']['l1_mshr_full_cycles']==0
    observer=None
    if mode['observe']:
        observer=read(folder/'observer.json')
        assert observer['retired_pim']==metrics['pim_instructions']
        assert observer['requests']==observer['checked']==metrics['pim_translation_requests']
        assert observer['physical_order']==physical['hash']
        chosen=observer['selected']
        for key in ('count','merged','tie_count_sum'):assert chosen[0][key]==sum(r[key] for r in chosen[1:])
        for i in range(16):assert chosen[0]['sum'][i]==sum(r['sum'][i] for r in chosen[1:])
        assert sum(chosen[0]['sum'])==measured['pim_critical_subaddress']['all_translation_cycles']['sum']
    baseline=reference['metrics']['cycles']
    return dict(model=model,mode=mode['name'],group=mode['group'],metrics=metrics,
                measurement_sha256=digest(measured),physical_order=physical['hash'],
                baseline_cycles=None if gate else baseline,
                reduction=None if gate else 1-metrics['cycles']/baseline,
                speedup=None if gate else baseline/metrics['cycles'],
                observer=observer)
