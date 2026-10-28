"""Generate complete dense projection inventories, without allocating weights."""
import hashlib
import json
from pathlib import Path

ALIGN = 2**21
VECTOR = 2**44


def build(c):
    hidden, inter = c['input_dim'], c['ffn_dim']
    kv = hidden // c['attention_heads'] * c['kv_heads']
    base = 2**32
    rows = []
    shapes = [('q', hidden, hidden, 0), ('k', hidden, kv, 0),
              ('v', hidden, kv, 0), ('o', hidden, hidden, 1),
              ('gate', hidden, inter, 2), ('up', hidden, inter, 2),
              ('down', inter, hidden, 3)]
    for layer in range(c['layers']):
        for op, m, n, buf in shapes:
            rows.append(dict(name=f'L{layer:03}_{op}', layer=layer, m=m, n=n,
                             base=base, vector=VECTOR + buf * ALIGN, role=op))
            base += ((2*m*n+ALIGN-1)//ALIGN+1)*ALIGN
    rows.append(dict(name='lm_head', layer=c['layers'], m=hidden, n=c['vocab_size'],
                     base=base, vector=VECTOR+4*ALIGN, role='lm_head'))
    return rows


def write_inventory(path, rows):
    path.write_text(''.join(f"{r['name']} {r['layer']} {r['m']} {r['n']} {r['base']} {r['vector']}\n" for r in rows), encoding='ascii')


def main(root):
    sources = json.loads((root/'pinned-inputs.json').read_text())
    cases=[]
    for short, cfg in zip(('qwen32b','qwen72b','llama405b'),sources['model_configs']):
        rows=build(cfg)
        assert len(rows)==7*cfg['layers']+1
        intervals=sorted((r['base'],r['base']+2*r['m']*r['n']) for r in rows)
        assert all(a[1] <= b[0] for a,b in zip(intervals,intervals[1:]))
        assert len({r['base'] for r in rows})==len(rows)
        assert all(r['m']%32==0 and r['n']%128==0 for r in rows)
        p=root/(short+'.txt'); write_inventory(p,rows)
        meta=dict(model=cfg['model'], source=cfg, matrices=rows,
            gemv_calls_per_token=len(rows), tokens=2, warmup_token=0, measured_token=1,
            active_projection_bytes=sum(2*r['m']*r['n'] for r in rows),
            active_projection_4k_pages=sum((2*r['m']*r['n']+4095)//4096 for r in rows),
            active_projection_2m_pages=sum((2*r['m']*r['n']+ALIGN-1)//ALIGN for r in rows),
            pim_instructions_per_token=sum(r['m']*r['n']//1024 for r in rows),
            inventory_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
            sequence='layer order; q,k,v,o,gate,up,down; lm_head; 128 outputs, 32 reduction, four slots',
            virtual_layout='Each matrix unique 2MiB-aligned range plus one 2MiB guard gap; unchanged across tokens/layouts/page policies',
            vector_layout='Five reusable activation-buffer slots, QKV share one, gate/up share one; address-only modeling assumption',
            tlb=dict(l1_entries=64,l1_ways=4,stlb_entries=1536,stlb_ways=6,
                     index='VPN modulo sets', replacement='LRU', fill='synchronous serial immediate; no back-invalidation',
                     coalescing='unique minimum-4KiB pages per PIM instruction in both arms'),
            scope='All dense weight GEMVs, all layers and all elements; functional serial TLB replay only',
            excluded=['embedding lookup','norm parameters','attention and KV traffic','CPU instructions and stores',
                      'PTE/cache/DRAM timing','in-flight walk merging','prefill','actual numeric inference'],
            timing_claims=False, sampling=False)
        (root/(short+'-contract.json')).write_text(json.dumps(meta,indent=2)+'\n')
        for layout in ('row','column'):
            for shift in (12,21):
                cases.append(dict(model=short,layout=layout,page_shift=shift,
                                  name=f'{short}-{layout}-{shift}',input=p.name))
    (root/'functional-plan.json').write_text(json.dumps(dict(cases=cases,planned=len(cases)),indent=2)+'\n')
    return cases


if __name__=='__main__':
    main(Path(__file__).resolve().parent)
