"""Reuse known global inventories and unchanged hardware; no large-file scan."""
import gzip
import hashlib
import json
from pathlib import Path
import sys
from policy import canonical_sha

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
OLD=REPO/'reports/stage540-sampled-traces'
OUT=REPO/'reports/stage541-layer-sampling'
SERVER='/home/xfy/projects/pim-gemv-stack-stage512-20260927'

def main():
    cfg=json.loads((REPO/'reports/stage539-full-model/evidence/configs/baseline.json').read_text())
    cfg['simulation']=dict(max_cycles=2000000000,summary_only=True)
    cfg['scope']='Stage541 same-policy all-layer reference and whole-layer sampling calibration'
    for model,rel in [('smollm17','stage536-smollm17-pilot-v1/smollm2-17b'),('qwen7b','stage536-qwen-large-pilot-v1/qwen25-7b')]:
        plan=json.loads((OUT/f'{model}-plan.json').read_text())
        validation=json.loads((OLD/f'{model}-validation.json').read_text())
        with gzip.open(OLD/'normalized'/f'{model}-v1/front_q.jsonl.gz','rt') as f:
            header=json.loads(next(f));vm=json.loads(next(f))
        conf=json.loads(json.dumps(cfg))
        if model=='qwen7b':conf['physical_layout']=dict(policy='champsim',seed=None)
        settings=dict(model=model,plan=plan,source=SERVER+'/'+rel+'/capture/native.jsonl.gz',
            source_identity=validation['source_identity'],markers_sha256=plan['markers_sha256'],
            remap=header['register_full_to_dense'],vm_map=vm,vm_sha256=canonical_sha(vm),
            page_count=sum(s['length']//s['page_size'] for s in vm['segments']),
            config=conf,mmu=SERVER+'/stage536-smollm17-pilot-v1/smollm2-17b/mmu.cfg',
            mmu_sha256='2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2',
            source_capture_scope='captured CPU/PIM execution; independent model numeric certification not added by this timing calibration')
        (OUT/f'{model}-settings.json').write_text(json.dumps(settings,indent=2)+'\n',encoding='utf-8')
        print(model,settings['page_count'],len(settings['remap']))

if __name__=='__main__':main()
