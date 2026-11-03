"""Plan the fixed comparison from the Stage541 archive and check each raw replay."""
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BASE = HERE.parent/'qwen-layer5-prefetch'
HIST = REPO/'reports/stage541-layer-sampling'
REPORT = REPO/'reports/llm-seven-tlb-capacity'
sys.path.extend([str(BASE), str(HERE.parent/'stage541-layer-sampling'), str(HERE.parent/'qwen-layer5-tlb-capacity')])
from jobs import digest, read
from run import GEOMETRIES
from validate_case import validate

MODELS = ('smollm17', 'qwen7b')
STOCK = '81c60cc92dbb226b4ffe709aa3872ab5fc1d598bd658f27442872603e0e70203'
MMU = REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg'


def manifest():
    files = {'worker.py':HERE/'worker.py', 'geometry.py':HERE.parent/'qwen-layer5-tlb-capacity/run.py',
             'jobs.py':BASE/'jobs.py', 'build.py':BASE/'build.py', 'walk_delta.h':BASE/'walk_delta.h',
             'runner.cc':HIST/'evidence/runner.cc', 'validate_case.py':HERE.parent/'stage541-layer-sampling/validate_case.py',
             'source-mmu.cfg':MMU, 'PLAN.md':REPORT/'PLAN.md'}
    cases = {}
    controls = {}
    for model in MODELS:
        plan = read(HIST/f'{model}-plan.json')
        assert digest(plan) == read(HIST/'POLICY.json')['plans_sha256'][model]
        for u in plan['units']:
            unit = model+'-'+u['name']
            old = HIST/'evidence/runs'/(unit+'-w1-baseline')
            job = read(old/'job.json')
            cache = read(HIST/'evidence/cache'/unit/'job.json')
            assert all(job[k] == v for k,v in cache.items() if k != 'producer_result')
            assert job['warmup_layers'] == 1 and job['warmup_begin'] == u['warmup_begins']['1']
            assert (job['begin'],job['end'],job['expected_pim']) == (u['begin'],u['end'],u['expected_pim'])
            archive = read(HIST/'traces'/(unit+'.receipt.json'))
            name = unit+'.jsonl.gz'
            assert archive['verified_locally'] and (HIST/'traces'/name).stat().st_size == archive['bytes']
            cfg = files.setdefault(model+'-config.json', old/'config.json')
            assert read(cfg) == read(old/'config.json')
            raw = read(old/'output.json')['summary']
            layout = raw['physical_layout']
            ctrl = dict(pages=layout['data_pages'], layout=layout['layout_sha256'])
            assert controls.setdefault(model, ctrl) == ctrl
            cases[unit] = dict(model=model,file=name,bytes=archive['bytes'],sha256=archive['sha256'],
                               warmup=job['begin']-job['warmup_begin'],count=u['instructions'],
                               expected_pim=u['expected_pim'],represented=u['represented_instructions'],
                               baseline=digest(raw['measurement']))
    order = [m+'-layer-005' for m in MODELS] + [u for u in cases if not u.endswith('layer-005')]
    assert len(cases) == len(set(order)) == 14
    return dict(order=order, cases=cases, controls=controls, stock=STOCK,
                files={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in files.items()}), files


def audit_case(blob, m, unit, tag):
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as archive:
        def data(name):
            return archive.extractfile(name).read()
        r = json.loads(data('receipt.json'))
        assert (r['id'],r['status'],r['slots'],r['binary']) == (f'{tag}-{unit}-4-off','passed',4,'stock')
        spec = m['cases'][unit]
        model = spec['model']
        old = HIST/'evidence/runs'/(unit+'-w1-baseline')
        assert json.loads(data('config.json')) == read(old/'config.json')
        l1,stlb = GEOMETRIES[tag]
        change = {'l1_entries 64':f'l1_entries {l1}','stlb_entries 1536':f'stlb_entries {stlb}'}
        assert data('mmu.cfg').decode().splitlines() == [change.get(s,s) for s in MMU.read_text().splitlines()]
        out = data('output.json')
        assert hashlib.sha256(out).hexdigest() == r['output_sha256']
    out = json.loads(out)
    raw = out['summary']['measurement']
    v = validate(out,dict(model=model,page_count=m['controls'][model]['pages']),read(old/'job.json'),'baseline')
    assert v['layout_sha256'] == m['controls'][model]['layout'] and r['measurement_sha256'] == digest(raw)
    if tag == 'base':
        assert r['measurement_sha256'] == spec['baseline']
    assert v['prefetch_issued'] == 0 and raw['prefetch']['policy'] == 'none'
    assert r['min_available'] >= 32*2**30 and r['peak_ram'] < 512*2**20
    assert r['peak_service_memory']+r['peak_ram'] < 8*2**30
    return dict(counts=raw_counts(raw,v),seconds=r['wall_seconds'],output_sha256=r['output_sha256'],
                measurement_sha256=r['measurement_sha256'],min_available=r['min_available'],
                peak_ram=r['peak_ram'],peak_service_memory=r['peak_service_memory'])


def raw_counts(raw,v):
    owners = raw['translation_accounting']['by_owner']
    keys = ('cycles','retired','pim_instructions','pim_translation_requests','cpu_translation_requests',
            'pim_l1_tag_misses','pim_stlb_tag_misses','independent_pim_walks','walk_cycles')
    counts = {k:v[k] for k in keys}
    counts.update(pim_stlb_lookups=sum(owners[k]['stlb']['tag_lookups'] for k in ('pim_matrix','pim_vector','pim_other')),
                  cpu_walks=owners['cpu']['completed_walks'],translation_cycles=raw['cycle_partition']['translation'])
    return counts


def archived_baseline(m,unit):
    spec = m['cases'][unit]
    model = spec['model']
    ref = HIST/'evidence/runs'/(unit+'-w1-baseline')
    raw = (ref/'output.json').read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    assert sha == read(ref/'result.json')['output_sha256']
    result = json.loads(raw)
    metrics = validate(result, dict(model=model,page_count=m['controls'][model]['pages']),read(ref/'job.json'),'baseline')
    measurement = result['summary']['measurement']
    assert digest(measurement) == spec['baseline'] and metrics['layout_sha256'] == m['controls'][model]['layout']
    return dict(counts=raw_counts(measurement,metrics),output_sha256=sha,measurement_sha256=spec['baseline'],source=str(ref.relative_to(REPO).as_posix()))
