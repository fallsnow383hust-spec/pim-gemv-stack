"""Validate the archived raw outputs independently of the remote acceptance receipts."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile

from replay import BASE, PRIOR, RAW, REPO, REPORT, read, sha

sys.path[:0] = [str(BASE), str(REPO/'experiments/stage541-layer-sampling')]
from jobs import collect_row, digest, WINDOWS, SLOTS
from validate_case import validate

NEW = ('pc_stride','markov_top1','ghb_pcdc')
REFS = ('off','next1','role1','walk4')


def summarize(row):
    fields = ('cycles','translation_cycles','pim_walks','pf_walks','all_walks','total_pte_dram',
              'issued','l1_full','stlb_full','pim','pim_requests','retired','layout','output_sha256')
    summary = {k:row[k] for k in fields}
    summary.update(outcomes=row['outcomes'], candidates=row['events']['candidates'],
                   known=row['events']['known_demand_duplicate'], queue_dropped=row['events']['queue_dropped'],
                   timely_lead_p50=row['timely_lead']['p50'], late_remaining_p50=row['late_remaining']['p50'],
                   queue_p50=row['queue_wait']['p50'])
    return summary


def main():
    manifest = read(PRIOR/'setup/manifest.json')
    expected = read(RAW/'expected.json')
    old_cfg = {key: read(PRIOR/'setup'/f'{key}-config.json') for key in manifest['controls'] if key != 'full_off'}
    mmu_source = (REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text()
    refs, rows = {}, {}
    for window in WINDOWS:
        for slots in SLOTS:
            for name in REFS:
                ident = f'{window}-{slots}-{name}'
                path = PRIOR/'runs'/ident
                r = read(path/'receipt.json')
                assert r['output_sha256'] == sha(path/'output.json')
                assert r['measurement_sha256'] == digest(read(path/'output.json')['summary']['measurement'])
                refs[ident] = summarize(r)
    min_avail, peak_memory, peak_ram = 2**63, 0, 0
    with tarfile.open(RAW/'outputs.tar.gz', 'r:gz') as tar:
        def load(path):
            with tar.extractfile(path) as f:
                return f.read()

        remote = json.loads(load('ledger.json'))
        completion = json.loads(load('complete.json'))
        assert completion == {'new':36, 'controls':2, 'plan_sha256':sha(REPORT/'PLAN.md')}
        assert json.loads(load('expected.json')) == expected
        ids = {f'{w}-{s}-{p}' for w in WINDOWS for s in SLOTS for p in NEW}
        ids |= {'q7_early-16-off','q7_early-16-next1'}
        assert set(remote) == ids and len(ids) == 38
        for ident in sorted(ids):
            prefix = 'runs/' + ident + '/'
            raw = load(prefix+'output.json')
            r = json.loads(load(prefix+'receipt.json'))
            assert hashlib.sha256(raw).hexdigest() == r['output_sha256'] == remote[ident]
            w, s, p = r['window'],r['slots'],r['policy']
            assert r['status'] == 'passed' and f'{w}-{s}-{p}' == r['id'] == ident
            spec = manifest['cases'][w]
            model = spec['model']
            cfg = json.loads(load(prefix+'config.json'))
            base = json.loads(json.dumps(old_cfg[model]))
            base['translation_prefetch'].update(policy={'off':'none','next1':'next_page'}.get(p,p), distance=1)
            assert base == cfg
            assert load(prefix+'mmu.cfg').decode().splitlines() == mmu_source.replace('l1_mshrs 4\n',f'l1_mshrs {s}\n').splitlines()
            obj = json.loads(raw)
            stats = obj['summary']
            m = stats['measurement']
            job = dict(unit=w,begin=spec['warmup'],end=spec['warmup']+spec['count'],warmup_begin=0,expected_pim=spec['expected_pim'])
            met = validate(obj, dict(model=model,page_count=manifest['controls'][model]['pages']), job,p)
            assert met['layout_sha256'] == manifest['controls'][model]['layout']
            assert m['prefetch']['policy'] == base['translation_prefetch']['policy']
            independent = collect_row(stats,met)
            assert all(r[k] == v for k,v in independent.items()) and r['measurement_sha256'] == digest(m)
            base_row = refs[f'{w}-{s}-off']
            assert (r['retired'],r['pim'],r['pim_requests'],r['layout']) == tuple(base_row[k] for k in ('retired','pim','pim_requests','layout'))
            if p in ('off','next1'):
                assert expected['gates'][p] == digest(m)
            if w == 's17_mid':
                assert r['cycles'] == base_row['cycles'] and r['issued'] == 0
            if s == 1088:
                assert r['l1_full'] == 0
            short = summarize(r)
            if p in ('markov_top1','ghb_pcdc'):
                lines = [l for l in load(prefix+'audit.log').decode().splitlines() if l.startswith('CLASSIC_AUDIT ')]
                assert len(lines) == 1 or (not lines and r['pim'] == 0)
                counts = list(map(int,lines[0].split()[1:])) if lines else [0]*4
                obs, raw_count, scored, correct = counts
                assert obs == r['pim_requests'] and raw_count == short['candidates']
                assert 0 <= correct <= scored <= raw_count <= obs
                short['audit'] = dict(zip(('observed','guesses','evaluated','correct'),counts))
            rows[ident] = short
            min_avail = min(min_avail,r['min_available'])
            peak_memory = max(peak_memory,r['peak_service_memory'])
            peak_ram = max(peak_ram,r['peak_ram'])
        build = json.loads(load('build.json'))
    resources = dict(min_available=min_avail, peak_service_bytes=peak_memory, peak_ram_bytes=peak_ram)
    assert min_avail>=32*2**30 and peak_memory+peak_ram <8*2**30 and peak_ram<512*2**20
    result = dict(completion=completion,build=build,sources=expected['files'],resources=resources,reference=refs,runs=rows)
    (REPORT/'results.json').write_text(json.dumps(result,sort_keys=True,ensure_ascii=False,indent=1)+'\n', encoding='utf-8')
    print('Validated',len(rows),'current runs and',len(refs),'prior reference outputs.')


if __name__ == '__main__':
    main()
