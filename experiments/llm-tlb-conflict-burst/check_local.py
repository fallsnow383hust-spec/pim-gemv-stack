"""Source-anchor and exact configuration-change checks before remote build."""
import ast
import hashlib
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[1]
sys.path.extend([str(HERE.parent/'qwen-layer5-prefetch'),str(HERE.parent/'stage541-layer-sampling')])
import instrument,audit,client

def main():
    for f in HERE.glob('*.py'):ast.parse(f.read_text())
    frozen=REPO/'reports/stage537-scale-pilot/local-final-source-check-r2/native'
    checks={}
    for label,path,fn in [('mmu',frozen/'mmu/mmu.cc',instrument.mmu),('pipeline',frozen/'champsim_stage3/pim_pipeline.cc',instrument.pipeline),('runner',REPO/'reports/stage541-layer-sampling/evidence/runner.cc',instrument.runner)]:
        raw=path.read_bytes();out=fn(raw)
        checks[label]=dict(original_sha256=hashlib.sha256(raw).hexdigest(),transformed_sha256=hashlib.sha256(out).hexdigest(),unique_anchors_passed=True)
    _,plan=client.prepare()
    for model in ('smollm17','qwen7b'):
        ref=audit.read(client.REPORT/(model+'-reference.json'))
        for mode in audit.MODES:
            before=dict(x.split() for x in ref['mmu'].splitlines() if x.strip())
            after=dict(x.split() for x in audit.config_mmu(ref['mmu'],mode).splitlines() if x.strip())
            changed={k for k in before if before[k]!=after[k]}
            assert changed==({'l1_ways'} if mode=='fa64' else {'l1_ways','l1_entries'} if mode=='fa256' else set())
            assert after['stlb_entries']=='1536' and after['stlb_ways']=='6' and after['l1_mshrs']=='4'
        bands=[list(map(int,s.split())) for s in (client.REPORT/(model+'-bands.txt')).read_text().splitlines()]
        warm=plan['models'][model]['job']['begin']-plan['models'][model]['job']['warmup_begin']
        expected=sum((b[4]//32)*(b[5]//32) for b in bands if b[0]>warm)
        assert expected==plan['models'][model]['job']['expected_pim']
    checks['configuration_differences']=dict(model_modes=8,passed=True)
    checks['pim_counts_from_dimensions']=True
    import json
    local={'counts':{1:{'walks':32772}}};wire=json.loads(json.dumps(local))
    assert local!=wire and json.loads(json.dumps(local))==wire
    wire['counts']['1']['walks']+=1
    assert json.loads(json.dumps(local))!=wire
    checks['json_key_normalization_preserves_values']=True
    audit.save(client.REPORT/'local-validation.json',checks)
    print('PASS: source anchors, eight exact configurations, full tile counts, Python syntax')
if __name__=='__main__':main()
