"""Freeze the non-full-model six-Oracle matrix and isolated runtime inputs."""
import copy
import hashlib
import json
from pathlib import Path

REPO=Path(__file__).resolve().parents[2]
OUT=REPO/'reports/pt5-oracle-20261107'
ROOT='/dev/shm/pim-pt5-oracle-20261107-v1'
MODES=('baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc')


def write(name,obj):
    p=OUT/name
    with p.open('x',encoding='utf8',newline='\n') as f:json.dump(obj,f,indent=2,ensure_ascii=False);f.write('\n')


def main():
    jobs=[];models={};historical=0
    old=REPO/'reports/stage541-layer-sampling'
    for model in ('smollm17','qwen7b'):
        settings=json.loads((old/f'{model}-settings.json').read_bytes())
        settings['mmu']=ROOT+'/mmu5.cfg'
        settings['config']['physical_layout']=dict(policy='champsim',seed=settings['config']['physical_layout'].get('seed'))
        settings['config']['scope']='Five-level page tables; selected whole-layer ROIs; CROSS MSHRs only'
        settings['config']['memory_hierarchy']['l1d']['mshrs']=16
        settings['config']['memory_hierarchy']['l2']['mshrs']=32
        settings['config']['memory_hierarchy']['llc']['mshrs']=64
        write(f'{model}-settings.json',settings)
        models[model]=dict(layers=settings['plan']['layers'],units=[u['name'] for u in settings['plan']['units'] if u['name']!='entry'],
                           source=settings['source'],source_identity=settings['source_identity'],page_count=settings['page_count'],
                           old_settings_sha256=hashlib.sha256((old/f'{model}-settings.json').read_bytes()).hexdigest())
    # Warm1 across both models first; the definition is fixed before timings exist.
    for warm in (1,4):
        for model in models:
            settings=json.loads((OUT/f'{model}-settings.json').read_bytes())
            for unit in settings['plan']['units']:
                if unit['name']=='entry':continue
                job=dict(model=model,unit=unit['name'],begin=unit['begin'],end=unit['end'],
                         warmup_begin=unit['warmup_begins'][str(warm)],warmup_layers=warm,expected_pim=unit['expected_pim'])
                p=old/'evidence/runs'/f'{model}-{unit["name"]}-w{warm}-baseline/result.json'
                historical+=7*json.loads(p.read_bytes())['seconds']
                for mode in MODES:
                    label=f'{model}-{unit["name"]}-w{warm}-{mode}'
                    jobs.append(dict(label=label,mode=mode,job=copy.deepcopy(job)))
    assert len(jobs)==168
    write('jobs.json',jobs)
    mmu=(REPO/'reports/llm-full-matrix-20261104/resume-20261105/raw/cases/qwen7b-pte_l2/mmu.cfg').read_text()
    assert mmu.count('l1_mshrs 4\n')==mmu.count('stlb_mshrs 4\n')==1
    mmu=mmu.replace('l1_mshrs 4\n','l1_mshrs 8\n').replace('stlb_mshrs 4\n','stlb_mshrs 16\n')+'pml5_entries 1\npml5_ways 1\n'
    with (OUT/'mmu5.cfg').open('x',encoding='utf8',newline='\n') as f:f.write(mmu)
    manifest=dict(schema='pt5-oracle-plan-v1',status='preparing_not_authorized_by_this_file_to_start',
        models=models,modes=MODES,formal_cases=168,baselines=24,oracles=144,
        warm1_cases=84,warm4_cases=84,page_table_levels=5,
        parameters=dict(l1_tlb_mshrs=8,stlb_mshrs=16,l1d_mshrs=16,l2_mshrs=32,llc_mshrs=64,
                        walkers=4,walk_ports=1,ptw_queue_entries=4,pte_transaction_slots=4,
                        stlb_ways=6,pwc_entries_root_to_leaf=[1,2,4,32],pwc_ways=[1,2,4,4],pwc_probe_cycles=2),
        scope='MSHR values adopted from screenshot CROSS column; five-level PT; not full CROSS reproduction',
        input='Existing native CPU/PIM captures; no new model capture or full-decode replay',
        comparison='Each Oracle versus its new same-window/same-warmup/same-five-level-layout baseline',
        exclusions=['full-model reference','entry ROI','prefetch/capacity matrices','32B or larger models'],
        historical_baseline_times_scaled_by_seven_hours=historical/3600,
        preliminary_compute_hours=[25,35],
        resource_policy=dict(lanes=1,simulator_cpu=8,producer_cpu=9,host_memory_reserve_gib=32,
             task_rss_plus_tmpfs_limit_gib=8,tmpfs_limit_mib=512,swap_bytes=0,address_space_gib=12,
             case_hours=2,campaign_hours=72,deadline_includes_wait_and_audit=True,
             prerequisite_inactive_unit='pim-qwen32b-oracle-20261107.service',
             admission_available_gib=50,admission_readings=3,admission_interval_seconds=10),
        audit='Producer complete, simulator exit0, counts, five-level layout/PWC, Oracle service provenance, local small-file SHA and acceptance',
        no_auto_retry=True,no_full_model_speedup_claim=True)
    write('manifest.json',manifest)
    print(json.dumps(dict(cases=168,baseline_time_scaled_hours=historical/3600)))


if __name__=='__main__':main()
