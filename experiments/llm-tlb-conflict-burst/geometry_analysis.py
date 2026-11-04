"""Explain first-page phases from frozen GEMV descriptors, without reading traces.

This is a functional enumeration of the captured four-slot loop geometry, not
another timing run or a predictor. CPU requests and delayed fills are absent.
"""
from collections import Counter
from pathlib import Path
import json

def analyze(report,model):
    plan=json.loads((report/'manifest.json').read_bytes())['models'][model]
    warm=plan['job']['begin']-plan['job']['warmup_begin']
    bands=[list(map(int,l.split())) for l in (report/(model+'-bands.txt')).read_text().splitlines()]
    seen=set();first=Counter();details=[]
    for n,(begin,end,base,ldm,m,k,invocation) in enumerate(bands):
        phases=Counter()
        for group in range(0,k,128):
            for row in range(0,m,32):
                for col in range(group,min(group+128,k)):
                    va=base+2*(col*ldm+row)
                    for vpn in range(va>>12,((va+2*min(32,m-row)-1)>>12)+1):
                        if vpn not in seen:
                            seen.add(vpn)
                            if begin>warm:phases[(row//32)%64]+=1
        if begin>warm:
            first.update(phases)
            details.append(dict(band=n,invocation=invocation,ldm=ldm,m=m,k=k,base_offset=base%4096,first_pages_by_round_mod64=dict(phases)))
    raw=json.loads((report/'raw'/(model+'-base')/'observer.json').read_bytes())
    # first_walk is column 3 + 9 of the declared observer schema.
    observed=Counter()
    for r in raw['rows']:
        if r[2]==1 and r[12]:observed[r[1]%64]+=r[12]
    return dict(predicted_first_matrix_pages=dict(first),observed_first_matrix_walks=dict(observed),
                exact_phase_counts_match=first==observed,descriptors=details,
                scope='Geometry only; this does not establish a realizable predictor or its lead time.')
if __name__=='__main__':
    report=Path(__file__).resolve().parents[2]/'reports/llm-tlb-conflict-burst'
    results={m:analyze(report,m) for m in ('smollm17','qwen7b')}
    (report/'geometry-analysis.json').write_text(json.dumps(results,indent=1)+'\n',encoding='utf8')
    for m,r in results.items():print(m,r['predicted_first_matrix_pages'],r['observed_first_matrix_walks'],r['exact_phase_counts_match'])
