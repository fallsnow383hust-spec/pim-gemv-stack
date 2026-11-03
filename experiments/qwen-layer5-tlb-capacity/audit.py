"""Check input/geometry, raw integer events, elapsed times, and the remote ledger locally."""
import hashlib
import json
import sys
import tarfile

from launch import HERE, RAW, REPORT, REPO, WINDOWS, replay

sys.path[:0] = [str(HERE), str(replay.BASE), str(REPO/'experiments/stage541-layer-sampling')]
from jobs import digest
from validate_case import validate
from run import GEOMETRIES


def audit():
    m = replay.read(replay.PRIOR/'setup/manifest.json')
    template = (REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text().splitlines()
    rows = {}
    with tarfile.open(RAW/'outputs.tar.gz', 'r:gz') as bundle:
        def raw(path):
            with bundle.extractfile(path) as f:
                return f.read()
        def load(path):
            return json.loads(raw(path))
        checkpoint = load('complete.json')
        assert checkpoint == dict(cases=28,baselines=4,plan_sha256=replay.sha(REPORT/'PLAN.md'))
        ledger = load('ledger.json')
        expected = load('expected.json')
        assert expected == replay.read(RAW/'expected.json')
        for tag,(l1,stlb) in GEOMETRIES.items():
            for window in WINDOWS:
                ident = f'{tag}-{window}-4-off'
                directory = f'runs/{ident}/'
                r = load(directory+'receipt.json')
                out = raw(directory+'output.json')
                assert r['id'] == ident and r['status'] == 'passed' and r['binary']=='stock'
                assert hashlib.sha256(out).hexdigest() == r['output_sha256'] == ledger[ident]
                spec = m['cases'][window]
                model = spec['model']
                orig_cfg = replay.read(replay.PRIOR/'runs'/f'{window}-4-off/config.json')
                assert load(directory+'config.json') == orig_cfg
                replacement = {'l1_entries 64':f'l1_entries {l1}','stlb_entries 1536':f'stlb_entries {stlb}'}
                assert raw(directory+'mmu.cfg').decode().splitlines() == [replacement.get(line,line) for line in template]
                result = json.loads(out)
                s = result['summary']['measurement']
                job = dict(unit=window,begin=spec['warmup'],end=spec['warmup']+spec['count'],
                           warmup_begin=0,expected_pim=spec['expected_pim'])
                v = validate(result,dict(model=model,page_count=m['controls'][model]['pages']),job,'baseline')
                assert v['layout_sha256'] == m['controls'][model]['layout'] and s['prefetch']['policy']=='none'
                assert r['measurement_sha256']==digest(s) and s['prefetch']['issued']==0
                if tag == 'base':
                    assert digest(s) == expected['baselines'][window]
                cpu = s['translation_accounting']['by_owner']['cpu']
                assert v['pim_translation_requests']==r['pim_requests']
                if tag != 'base':
                    assert r['pim_requests'] == rows[f'base-{window}-4-off']['pim_requests']
                assert r['cycles']==s['cycles'] and r['pim_walks']==v['independent_pim_walks']
                assert r['min_available']>=32*2**30 and r['peak_ram']<512*2**20
                assert r['peak_service_memory']+r['peak_ram']<8*2**30
                fields = ('cycles','wall_seconds','layout','pim_requests','pim_walks','translation_cycles','all_walks',
                          'total_pte_dram','retired','min_available','peak_ram','peak_service_memory','output_sha256')
                rows[ident] = {k:r[k] for k in fields}
                rows[ident].update(l1_entries=l1,stlb_entries=stlb,pim_l1_miss=v['pim_l1_tag_misses'],
                    pim_stlb_miss=v['pim_stlb_tag_misses'],cpu_walks=cpu['completed_walks'],
                    cpu_l1_miss=cpu['l1']['tag_misses'],cpu_stlb_miss=cpu['stlb']['tag_misses'],
                    pim_stlb_lookups=sum(s['translation_accounting']['by_owner'][k]['stlb']['tag_lookups']
                                         for k in ('pim_matrix','pim_vector','pim_other')))
        assert set(rows)==set(ledger)
        binary = load('build.json')['stock']
    times = {}
    historic = REPO/'reports/stage541-layer-sampling/evidence/runs'
    for model in ('smollm17','qwen7b'):
        paths = [historic/f'{model}-full-baseline/result.json']
        for depth in (1,4):
            selected = sorted(historic.glob(f'{model}-*-w{depth}-baseline/result.json'))
            assert len(selected)==7
            paths.extend(selected)
        times[model] = {p.parent.name:replay.read(p)['seconds'] for p in paths}
    return dict(rows=rows,stock_binary=binary,expected=expected,archived_wall_seconds=times,
                total_case_seconds=round(sum(r['wall_seconds'] for r in rows.values()),2))


def write_tables(data):
    labels = ('7B 前段','7B 中段','1.7B 前段','1.7B 中段（纯 CPU）')
    lines = ['# 按同窗 baseline 计算的周期减少','',
             '|L1 / STLB 项数|'+'|'.join(labels)+'|','|---|---:|---:|---:|---:|']
    rows = data['rows']
    for tag,(l1,stlb) in GEOMETRIES.items():
        gain = [100*(1-rows[f'{tag}-{w}-4-off']['cycles']/rows[f'base-{w}-4-off']['cycles']) for w in WINDOWS]
        lines.append(f'|{l1} / {stlb}|'+ '|'.join(f'{v:+.3f}%' for v in gain)+'|')
    lines += ['','|窗口|L1 / STLB|总周期|PIM L1 miss|PIM STLB 查询|PIM STLB miss|PIM 独立查表|CPU 独立查表|翻译阻塞周期|墙钟秒|',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for label,w in zip(labels,WINDOWS):
        for tag,(l1,stlb) in GEOMETRIES.items():
            r = rows[f'{tag}-{w}-4-off']
            keys = ('cycles','pim_l1_miss','pim_stlb_lookups','pim_stlb_miss','pim_walks','cpu_walks','translation_cycles','wall_seconds')
            lines.append(f'|{label}|{l1} / {stlb}|'+ '|'.join(str(r[k]) for k in keys)+'|')
    (REPORT/'TABLES.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__ == '__main__':
    data = audit()
    (REPORT/'results.json').write_text(json.dumps(data,sort_keys=True,indent=1)+'\n',encoding='utf-8')
    write_tables(data)
    print('Validated',len(data['rows']),'cases and four historical baseline matches.')
