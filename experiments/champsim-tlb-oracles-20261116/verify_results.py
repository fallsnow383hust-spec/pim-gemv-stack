"""Independently compare both downloaded ROI outputs with the accepted November 15 controls."""
import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
REPORTS = HERE.parents[1] / 'reports'
OUT = REPORTS / 'champsim-tlb-oracles-20261116'
OLD = REPORTS / 'champsim-leaf-wait-20261115'


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def settings(path):
    return dict(line.split() for line in path.read_text().splitlines() if line.strip())


def comparison(before, after):
    return dict(cycles_saved=before-after, speedup=before/after, cycle_reduction_percent=100*(before-after)/before)


def main():
    served = load(OUT/'formal-receipt.json')
    previous = load(OLD/'formal-results.json')
    gates = load(OUT/'gates.json')
    assert served['status'] == 'completed' and set(served['cases']) == {'mshr-release','all-hit'}
    assert gates['status'] == 'passed' and served['pipeline_sha256'] == previous['pipeline_sha256']
    assert served['input_sha256'] == previous['input_sha256']
    base_cfg = settings(OLD/'original-hold.cfg')
    base_raw = OLD/'original-hold-output.json'
    assert digest(base_raw) == served['baseline_output_sha256'] == previous['cases']['original-hold']['output_sha256']
    base_summary = load(base_raw)['summary']
    baseline = base_summary['measurement']['cycles']
    assert baseline == served['baseline_cycles'] == 29554469
    by_case = {}
    for name, info in served['cases'].items():
        is_hit = name == 'all-hit'
        path = OUT/(name+'-output.json')
        cfg = HERE/(name+'.cfg')
        expected = {'all_demand_l1_hit':'1'} if is_hit else {'l1_mshrs':'1088','stlb_mshrs':'1088','pwc_leaf_wait_release':'1'}
        assert settings(cfg) == dict(base_cfg, **expected) and digest(cfg) == info['cfg_sha256']
        assert info['binary_sha256'] == (gates['binary_sha256'] if is_hit else previous['binary_sha256'])
        obs = info['metrics']
        assert digest(path) == obs['output_sha256'] and info['runtime']['exit_code'] == 0
        assert info['runtime']['min_mem_available'] >= 32*2**30 and info['runtime']['max_swap'] == 0
        s = load(path)['summary']; m = s['measurement']; q = m['mmu']; fetch = m['instruction_translation']
        layout = s['physical_layout']; h = s['memory_hierarchy']
        assert s['status'] == 'passed' and s['instructions'] == s['retired'] == 27121567
        assert m['warmup_instructions'] == 19027196 and m['instructions'] == m['retired'] == 8094371
        assert m['pim_instructions'] == m['pim_isa']['completed'] == 476160
        assert m['translation_requests'] == base_summary['measurement']['translation_requests']
        assert m['data_requests'] == base_summary['measurement']['data_requests']
        assert all(layout[k] == base_summary['physical_layout'][k] for k in ('page_table_levels','data_pages','instruction_pages','layout_sha256','inventory_sha256'))
        assert s['mmu_final_occupancy'] == [0]*5 and s['instruction_translation']['final_itlb_mshrs'] == 0
        assert h['pte_issued'] == h['pte_completed'] and h['data_issued']+h['data_merges'] == h['data_completed']
        slots = 8 if is_hit else 1088
        assert s['mmu_resources'] == dict(l1_mshrs=slots,stlb_mshrs=16 if is_hit else 1088,pending_queue=4,walkers=4,page_table_levels=4)
        assert s['instruction_translation']['itlb_mshrs'] == 4
        for window in (s,m):
            mmu = window['mmu']; f = window['instruction_translation']; leaf = mmu['leaf_wait']
            assert window['translation_requests'] == window['translation_responses'] and window['data_requests'] == window['data_responses']
            assert f['requests'] == f['completed'] == f['hits']+f['misses'] and f['requests'] > 0
            assert window['prefetch']['issued'] == 0 and not window['neighborhood']['enabled']
            assert leaf['release_on_accept'] == (not is_hit) and leaf['release_count'] == leaf['release_completed']
            if is_hit:
                assert s['all_demand_l1_hit'] and f['misses'] == f['walks'] == 0
                assert mmu['walks'] == mmu['pte_references'] == mmu['memory_transactions'] == leaf['release_count'] == 0
                for owner in window['translation_accounting']['by_owner'].values():
                    l1 = owner['l1']
                    assert l1['effective_hits'] == l1['tag_lookups'] == l1['probes'] == owner['requests'] == owner['completed']
                    assert l1['oracle_bypasses'] == owner['stlb']['probes'] == 0
            else:
                assert mmu['l1_mshr_full_cycles'] == mmu['stlb_mshr_full_cycles'] == 0
                assert mmu['pte_references'] >= mmu['walks'] >= leaf['release_count'] > 0 and mmu['memory_transactions'] > 0
        owners = m['translation_accounting']['by_owner']
        pages = dict(ifetch=fetch['requests'], cpu_data=owners['cpu']['requests']-fetch['requests'],
                     pim_matrix=owners['pim_matrix']['requests'], pim_vector=owners['pim_vector']['requests'])
        assert all(n > 0 for n in pages.values()) and sum(pages.values()) == m['translation_requests'] + fetch['requests']
        assert obs['cycles'] == m['cycles'] and obs['walks'] == q['walks'] and obs['release_count'] == q['leaf_wait']['release_count']
        by_case[name] = dict(cycles=m['cycles'], against_base=comparison(baseline,m['cycles']), translation_requests=pages,
                             walks=q['walks'],pte_refs=q['pte_references'],pte_lines=q['memory_transactions'],
                             release_count=q['leaf_wait']['release_count'],mean_wait_for_walker=q['ptw_queue_wait_cycles']['avg'],
                             dtlb_full=q['l1_mshr_full_cycles'],stlb_full=q['stlb_mshr_full_cycles'],pte_slots_blocked=q['pte_memory_full_cycles'],
                             peaks_full_run=dict(dtlb=s['mmu']['peak_l1_mshrs'],stlb=s['mmu']['peak_stlb_mshrs'],itlb=s['instruction_translation']['peak_itlb_mshrs']),
                             output_sha256=digest(path), cfg_sha256=digest(cfg), binary_sha256=info['binary_sha256'])
    combo = by_case['mshr-release']['cycles']; hit = by_case['all-hit']['cycles']
    extra = {cap:comparison(previous['cases'][cap]['cycles'],combo) for cap in ('original-release','expanded-release')}
    result = dict(status='accepted',input_sha256=served['input_sha256'],layout_sha256=previous['layout_sha256'],baseline_cycles=baseline,
                  measurement_instructions=8094371,pim_instructions=476160,cases=by_case,
                  capacity_effect_with_release=extra,cycles_between_the_two_oracles=combo-hit)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
