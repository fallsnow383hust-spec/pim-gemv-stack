"""Freeze sampling definitions from existing small sidecars before any run."""
import json
from pathlib import Path
from policy import build_plan, selected_strata, canonical_sha, POLICY_ID

REPO=Path(__file__).resolve().parents[2]
OLD=REPO/'reports/stage540-sampled-traces'
OUT=REPO/'reports/stage541-layer-sampling'


def main():
    OUT.mkdir(exist_ok=False)
    plans={}
    for model,layers in [('smollm17',24),('qwen7b',28)]:
        markers=[json.loads(s) for s in (OLD/'inputs'/f'{model}-markers.jsonl').read_text().splitlines()]
        plan=build_plan(markers,layers,model)
        plan['markers_sha256']=__import__('hashlib').sha256((OLD/'inputs'/f'{model}-markers.jsonl').read_bytes()).hexdigest()
        plans[model]=plan
        (OUT/f'{model}-plan.json').write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
    policy=dict(policy_id=POLICY_ID, frozen_before_measurement=True,
        shared_models={m:dict(layers=l,selected_layers_one_based=[s['selected_layer']+1 for s in selected_strata(l)])
                       for m,l in [('smollm17',24),('qwen7b',28),('qwen32b',64),('qwen72b',80),('llama405b',126)]},
        plans_sha256={m:canonical_sha(p) for m,p in plans.items()},
        cases=['baseline','pim_l1','pim_stlb','pc_role_stride'],
        warmup_layers=[1,4], actual_models_this_round=['smollm17','qwen7b'],
        gates=dict(cycle_relative_error_max=0.02,baseline_pim_mpki_relative_error_max=0.05,
                   baseline_mean_walk_latency_relative_error_max=0.10,
                   reduction_error='abs(sample-full) <= min(0.005,max(0.0005,0.2*abs(full)))',
                   neutral_resolution=0.001,
                   note='Predeclared engineering calibration targets, not ISCA rules. Effects below 0.1 percentage point are treated as unresolved/neutral, not proven speedups.'),
        limitations=['Only captured 1+1 decode and existing column-major PIM layout.',
                     '1/4 layers are hypotheses to test, not guaranteed sufficient warmup.',
                     'Large-model selection is a frozen policy, not completed capture or measured performance.',
                     'Full and sampled runs share the same input semantics, global page inventory, physical layout and hardware.',
                     'Full reference uses the same ROI warmup drain as Stage539; separate sample drains contribute to measured sampling error.'])
    policy['policy_sha256']=canonical_sha(policy)
    (OUT/'POLICY.json').write_text(json.dumps(policy,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(policy,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
