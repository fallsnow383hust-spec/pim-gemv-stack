"""Freeze report evidence and reproduce miss-order statistics; no simulation or input-trace I/O."""
from pathlib import Path
from collections import defaultdict, Counter
import hashlib
import json
import datetime
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
DATA = ROOT/'data'
DATA.mkdir(exist_ok=True)
sources = []

def read(rel):
    p=REPO/rel; b=p.read_bytes()
    sources.append(dict(path=rel, bytes=len(b), sha256=hashlib.sha256(b).hexdigest()))
    return json.loads(b) if p.suffix=='.json' else b.decode('utf-8-sig')

def table(text):
    rows=[]; started=False
    for line in text.splitlines():
        if line.startswith('|'):
            parts=[s.strip() for s in line.strip('|').split('|')]
            if all(set(p)<=set('-: ') for p in parts): continue
            rows.append(parts); started=True
        elif started: break
    return rows

def number(s):
    return float(s.replace(',','').replace('%','').replace('−','-'))

result=dict(created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    repo_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip(),
    scope='Existing validated 1.7B/7B results and offline ordering analysis; no new simulation; 32B excluded')
result['queue']=read('reports/llm-translation-queues/summary.json')
result['walker_only']=read('reports/llm-walker-only/summary.json')
result['conflict']=read('reports/llm-tlb-conflict-burst/summary.json')
result['geometry']=read('reports/llm-tlb-conflict-burst/geometry-analysis.json')
result['opportunity']=read('reports/qwen-layer5-prefetch/opportunity.json')
capacity=read('reports/llm-seven-tlb-capacity/LAYER5.md')
result['capacity']={}
for m,h in [('smollm17','## 1.7B 第 5 层'),('qwen7b','## 7B 第 5 层')]:
    rows=table(capacity.split(h,1)[1]); result['capacity'][m]=[]
    for r in rows[1:]:
        d=dict(config=r[0],cycles=int(number(r[1])),l1_miss=int(number(r[2])),stlb_probes=int(number(r[3])),
               stlb_miss=int(number(r[4])),pim_walks=int(number(r[5])))
        result['capacity'][m].append(d)
    base=result['capacity'][m][0]['cycles']
    for r in result['capacity'][m]:r['reduction']=1-r['cycles']/base

stage=read('reports/stage541-layer-sampling/FINAL_REPORT.md')
result['full_oracles']=table(stage.split('## 完整参考',1)[1])[1:]
result['calibration']=table(stage.split('## 前1/4层加权周期及收益校准',1)[1])[1:]
paired=read('reports/llm-paired-pages/RESULTS.md')
result['paired_pages']=table(paired)[1:]
result['layer_oracles']={}
for m in ('smollm17','qwen7b'):
    cases={mode:read(f'reports/stage541-layer-sampling/evidence/runs/{m}-layer-005-w1-{mode}/metrics.json')
           for mode in ('baseline','pim_l1','pim_stlb','pc_role_stride')}
    result['layer_oracles'][m]={mode:dict(cycles=d['cycles'],reduction=1-d['cycles']/cases['baseline']['cycles']) for mode,d in cases.items()}
pref=read('reports/qwen-layer5-prefetch/REPORT.md')
result['prefetch_full']=table(pref.split('## 完整 7B 第 5 层',1)[1])[1:]
science=read('reports/stage542-science-sampling/REPORT.md')
result['science']=table(science.split('## 完整8+32参考与采样误差',1)[1])[1:]
for rel in ['reports/llm-translation-queues/REPORT.md','reports/llm-walker-only/REPORT.md','reports/qwen-layer5-prefetch/PLAN.md',
            'reports/llm-tlb-conflict-burst/ANALYSIS.md','reports/llm-layer5-promotion/REPORT.md',
            'reports/llm-paired-pages/REPORT.md','reports/llm-translation-queues/final-audit.json',
            'reports/llm-walker-only/final-audit.json','reports/llm-tlb-conflict-burst/final-audit.json']:
    read(rel)

patterns={}
for m,expected in [('smollm17',32772),('qwen7b',113893)]:
    rel=f'reports/llm-tlb-conflict-burst/raw/{m}-base/walk-events.tsv'
    receipt=read(f'reports/llm-tlb-conflict-burst/raw/{m}-base/accepted.json')
    # This is a small archived diagnostic event file, not the model's large mixed input trace.
    raw=(REPO/rel).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==receipt['evidence']['walk-events.tsv']
    sources.append(dict(path=rel,bytes=len(raw),sha256=receipt['evidence']['walk-events.tsv'],archived_diagnostic=True))
    all_events=[tuple(map(int,line.split())) for line in raw.splitlines()]
    assert len(all_events)==expected
    es=sorted((e for e in all_events if e[2]==1),key=lambda e:e[5])
    assert len(es)==len({e[5] for e in es})
    bands=[list(map(int,l.split())) for l in read(f'reports/llm-tlb-conflict-burst/{m}-bands.txt').splitlines()]
    streams=defaultdict(list); groups=defaultdict(list); footprints=defaultdict(set)
    for e in es:
        streams[e[1],e[7]].append(e);groups[e[7],e[3]>>3].append(e);footprints[e[3]>>3].add(e[3])
    regional=Counter();grain=defaultdict(Counter)
    for (pc,band),rs in streams.items():
        for a,b in zip(rs,rs[1:]):
            regional[(b[3]>>9)-(a[3]>>9)]+=1
            grain[bands[band][3],a[0]==b[0], 'vpn'][b[3]-a[3]]+=1
            grain[bands[band][3],a[0]==b[0], 'pte_line'][(b[3]>>3)-(a[3]>>3)]+=1
    assert sum(regional.values())==len(es)-len(streams)
    orders=defaultdict(Counter)
    for (band,line),rs in groups.items():
        seen=set();order=[]
        for r in rs:
            if r[3] not in seen:seen.add(r[3]);order.append(r[3]&7)
        if len(order)==8:orders[bands[band][3]][tuple(order)]+=1
    n=sum(regional.values());changes=n-regional[0]
    patterns[m]=dict(weight_walks=len(es),streams=len(streams),pc_count=len({e[1] for e in es}),
        pairs=n,same_region=regional[0],region_changes=changes,region_deltas=dict(regional),
        same_region_fraction=regional[0]/n,back_one_fraction_of_changes=regional[-1]/changes,
        global_pte_groups=len(footprints),full_global_pte_groups=sum(len(v)==8 for v in footprints.values()),
        pte_orders=[dict(ldm=ldm,column_bytes=ldm*2,complete_lines=sum(c.values()),
                        order_count=len(c),patterns=[dict(order=list(p),count=k) for p,k in c.most_common()],
                        cyclic_increasing=sum(k for p,k in c.items() if all(p[i]==(p[0]+i)%8 for i in range(8))))
                    for ldm,c in sorted(orders.items())],
        deltas=[dict(ldm=k[0],within_instruction=k[1],unit=k[2],n=sum(v.values()),values=dict(v)) for k,v in grain.items()])
    if m=='qwen7b':
        chosen=[e for e in streams[0x72b533,13] if e[8]==0 and e[9] in (8,24,40)]
        assert len(chosen)==24 and len({e[3] for e in chosen})==24 and all(e[10]==1 for e in chosen)
        line0=chosen[0][3]>>3;reg0=chosen[0][3]>>9
        patterns[m]['example']=[dict(round=r,pc='0x72b533',band=13,group=0,
                                    pte_lines=[(e[3]>>3)-line0 for e in chosen if e[9]==r],
                                    regions=[(e[3]>>9)-reg0 for e in chosen if e[9]==r]) for r in (8,24,40)]
result['patterns']=patterns
assert result['opportunity']['4']['one_step']['counts']['correct']==292
assert patterns['smollm17']['same_region']==32447 and patterns['qwen7b']['same_region']==108403
assert patterns['qwen7b']['example'][0]['pte_lines']==[0,5,9,14,18,23,28,32]
for row in result['queue']['rows']:
    base=next(x['cycles'] for x in result['queue']['rows'] if x['model']==row['model'] and x['mode']=='base')
    assert abs((1-row['cycles']/base)*100-row['save_vs_base_pct'])<1e-10
result['source_manifest']=list({x['path']:x for x in sources}.values())
(DATA/'evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
(DATA/'miss-patterns.json').write_text(json.dumps(patterns,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
(DATA/'source-manifest.json').write_text(json.dumps(result['source_manifest'],ensure_ascii=False,indent=1)+'\n',encoding='utf8')
print(json.dumps(dict(source_files=len(result['source_manifest']),pattern_checks=True,queue_reduction_checks=14,
                     scope=result['scope'],event_counts={m:p['weight_walks'] for m,p in patterns.items()})))
