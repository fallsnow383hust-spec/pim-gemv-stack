"""Reopen the evidence on disk, pair within a unit, and weight raw counters exactly."""
import argparse
from fractions import Fraction
from evidence import archived_baseline, audit_case, GEOMETRIES, HIST, manifest, MODELS, read, REPORT
from launch import RAW, save


def summarize(layer_only):
    m,_ = manifest()
    assert read(RAW/'build.json')['stock'] == m['stock']
    assert read(RAW/'layer5-v3/status.json')['phase']=='complete'
    if not layer_only:
        assert read(RAW/'rest-v3/status.json')['phase']=='complete'
    rows = {}
    metadata = {}
    for u in [x for x in m['order'] if not layer_only or x.endswith('layer-005')]:
        prior = u=='smollm17-layer-005'
        folder=RAW if prior else RAW/('layer5-v3' if u.endswith('layer-005') else 'rest-v3')
        provenance=read(folder/'manifest.json')
        assert provenance['cases'][u]==m['cases'][u] and provenance['stock']==m['stock']
        metadata[folder.name]=dict(files=provenance['files'],status=read(folder/'status.json'))
        for tag in GEOMETRIES:
            ident = f'{tag}-{u}-4-off'
            if tag=='base' and not prior:
                row=archived_baseline(m,u)
            else:
                row=audit_case((folder/(ident+'.tar.gz')).read_bytes(),m,u,tag)
            assert row == read(folder/(ident+'.json'))
            rows[ident] = row
    groups = {}
    for model in MODELS:
        units = [u for u in m['order'] if m['cases'][u]['model']==model]
        assert len(units)==7
        scopes=[('layer5',[model+'-layer-005'])]
        if not layer_only:
            scopes.append(('seven',units))
        for scope, selected in scopes:
            totals = {}
            for tag in GEOMETRIES:
                counts = {}
                for u in selected:
                    spec = m['cases'][u]
                    w = Fraction(spec['represented'],spec['count']) if scope=='seven' else Fraction(1)
                    values = rows[f'{tag}-{u}-4-off']['counts']
                    base = rows[f'base-{u}-4-off']['counts']
                    for k in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
                        assert values[k] == base[k]
                    for k,v in values.items():
                        counts[k] = counts.get(k,0) + w*v
                assert all(v.denominator==1 for v in counts.values())
                total = {k:int(v) for k,v in counts.items()}
                if scope=='seven':
                    full = read(HIST/(model+'-plan.json'))['full']
                    assert total['retired']==full['instructions'] and total['pim_instructions']==full['expected_pim']
                totals[tag] = total
                total['cycle_saving_percent'] = 100*(1-total['cycles']/totals['base']['cycles'])
                for level in ('l1','stlb'):
                    total[level+'_mpki'] = 1000*total['pim_'+level+'_tag_misses']/total['retired']
                total['mean_walk_cycles'] = total['walk_cycles']/total['independent_pim_walks']
            groups[model+'-'+scope] = totals
    assert len(rows)==(14 if layer_only else 98)
    data = dict(protocols=metadata,stock=m['stock'],groups=groups,rows=rows,
                inputs={k:v for k,v in m['cases'].items() if not layer_only or k.endswith('layer-005')})
    save(REPORT/('layer5-results.json' if layer_only else 'results.json'),data)
    return data


def tables(data):
    groups = data['groups']
    groupnames = list(groups)
    layer_only=len(groups)==2
    names = ['1.7B 第 5 层','7B 第 5 层'] if layer_only else ['1.7B 第 5 层','1.7B 七单元','7B 第 5 层','7B 七单元']
    lines = [('# 两个 LLM 完整第 5 层的 TLB 扩容' if layer_only else '# LLM 完整第 5 层及七单元 TLB 扩容'),'',
             '每格为相对本列原容量节省的总周期百分比，越大越快。','',
             '| L1 / STLB 项数 | '+' | '.join(names)+' |','|---|'+'---:|'*len(names)]
    for tag,(l1,stlb) in GEOMETRIES.items():
        gains = [groups[g][tag]['cycle_saving_percent'] for g in groupnames]
        lines.append(f'| {l1} / {stlb} | '+' | '.join(f'{x:+.4f}%' for x in gains)+' |')
    for name,g in zip(names,groupnames,strict=True):
        lines += ['',f'## {name}','','| L1 / STLB | 总周期 | PIM L1 miss | PIM STLB 查询 | PIM STLB miss | PIM 独立 walk | CPU 独立 walk | 翻译阻塞周期 |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|']
        for tag,(l1,stlb) in GEOMETRIES.items():
            row = groups[g][tag]
            fields = ('cycles','pim_l1_tag_misses','pim_stlb_lookups','pim_stlb_tag_misses','independent_pim_walks','cpu_walks','translation_cycles')
            lines.append(f'| {l1} / {stlb} | '+' | '.join(f'{row[k]:,}' for k in fields)+' |')
    (REPORT/('LAYER5.md' if layer_only else 'TABLES.md')).write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--layer5',action='store_true')
    tables(summarize(parser.parse_args().layer5))
