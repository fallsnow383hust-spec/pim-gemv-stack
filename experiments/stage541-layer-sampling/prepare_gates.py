import json
from pathlib import Path
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
OLD=REPO/'reports/stage540-sampled-traces'
OUT=REPO/'reports/stage541-layer-sampling'

def main():
    rows=json.loads((OLD/'replay-validation.json').read_text())['validated']
    for model in ('smollm17','qwen7b'):
        row=next(r for r in rows if r['model']==model and r['case']=='baseline')
        response=json.loads((OLD/'runs'/row['directory']/'response.json').read_text())
        s=response['output']['summary']
        expected=dict(measurement=s['measurement'],whole_cycles=s['cycles'],layout_sha256=s['physical_layout']['layout_sha256'])
        (OUT/(model+'-expected.json')).write_text(json.dumps(expected,separators=(',',':'))+'\n')
        plan=json.loads((OLD/(model+'-plan.json')).read_text())
        u=plan['samples'][0]
        gate=dict(model=model,unit='equivalence-gate',begin=u['measured_begin'],end=u['measured_end'],
                  warmup_begin=u['warmup_begin'],warmup_layers=None,expected_pim=row['pim_instructions'],legacy_gate=True)
        (OUT/(model+'-gate.json')).write_text(json.dumps(gate,indent=2)+'\n')

if __name__=='__main__':main()
