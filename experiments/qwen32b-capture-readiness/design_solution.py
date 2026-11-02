"""Offline planning only: union of frozen layer windows and resource proposal.

Abstract segment positions are not captured instruction counts. No model/trace,
SSH, subprocess, allocator stress, or experiment launcher is used here.
"""
import bisect
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/qwen32b-capture-solution-20261102'
POLICY = ROOT / 'experiments/stage541-layer-sampling/policy.py'
spec = importlib.util.spec_from_file_location('frozen_layer_policy', POLICY)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)
GIB = 2**30


def union(intervals):
    result = []
    for a, b in sorted(intervals):
        if not a < b:
            raise ValueError('empty/reversed interval')
        if result and a <= result[-1][1]:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result


def design(layers, warmup):
    # Each token: entry, L layers, head/tail. Coordinates count segments ONLY.
    width = layers+2
    selected = [s['selected_layer']+1 for s in policy.selected_strata(layers)]
    qs = list(range(1, layers+1)) + list(range(width+1, width+layers+1))
    units = [('entry', width, width+1)]
    units += [(f'layer-{i:03}', width+i, width+i+1) for i in selected]
    units += [('head_tail', width+layers+1, 2*width)]
    windows = []
    for name, begin, end in units:
        pos = bisect.bisect_left(qs, begin)
        warm = qs[max(0, pos-warmup)]
        windows.append(dict(unit=name, warmup_begin=warm, measure_begin=begin, end=end))
    merged = union((w['warmup_begin'], w['end']) for w in windows)
    kept = {n for a,b in merged for n in range(a,b)}
    token_layers = [[i for i in range(1,layers+1) if token*width+i in kept] for token in (0,1)]
    heads = sum(token*width+layers+1 in kept for token in (0,1))
    assert all(set(range(w['warmup_begin'],w['end'])) <= kept for w in windows)
    return dict(selected_layers=selected, windows=windows, union_segments=merged,
                kept_layer_ids_by_token=token_layers, kept_heads=heads,
                kept_layer_intervals=sum(map(len,token_layers)))


def main():
    old = json.loads((ROOT/'reports/qwen32b-capture-readiness-20261102/budget.json').read_text())
    cfg = json.loads((ROOT/'reports/qwen32b-capture-readiness-20261102/official-metadata.json').read_text())['sources']['config']['config']
    host = json.loads((OUT/'host-storage.json').read_text())
    w1, w4 = design(64,1), design(64,4)
    kept1 = {n for a,b in w1['union_segments'] for n in range(a,b)}
    kept4 = {n for a,b in w4['union_segments'] for n in range(a,b)}
    assert kept1 <= kept4
    assert w4['selected_layers'] == [1,11,32,53,64]
    assert w4['kept_layer_ids_by_token'][0] == [61,62,63,64]
    assert w4['kept_layer_ids_by_token'][1] == [1,*range(7,12),*range(28,33),*range(49,54),*range(60,65)]
    assert w4['kept_layer_intervals']==25 and w4['kept_heads']==2
    h=cfg['hidden_size'];head_tiles=h*cfg['vocab_size']//1024
    full_tiles=old['arithmetic']['pim_tiles_for_1_plus_1']
    per_layer=(full_tiles//2-head_tiles)//64
    selected_tiles=25*per_layer+2*head_tiles
    full_trace=old['capture_estimates_NOT_MEASURED']['native_gzip_bytes']
    selected_est=full_trace*selected_tiles/full_tiles
    # Workload byte budget, not measured read traffic: all projections once per
    # pass (prefill plus two decode), and embedding source once as a lower-order term.
    pass_bytes=old['arithmetic']['active_projection_bytes']
    result={
        'status':'DESIGN_ONLY_NOT_APPROVED_NOT_CAPTURED',
        'recommended_route':'one read-only BF16 GGUF on server; demand-paged full VA; bounded cgroup; online union capture',
        'arithmetic_only':True, 'warmup1':w1,'warmup4':w4,
        'storage_estimates_not_measured':dict(full_native_gzip_gib=full_trace/GIB,
            union_pim_instructions=selected_tiles, full_pim_instructions=full_tiles,
            union_pim_fraction=selected_tiles/full_tiles, union_native_gzip_gib=selected_est/GIB,
            chunk_mib=128, queue_mib=16, total_trace_cap_gib=8,
            note='PIM-count scaling is not a bound on CPU bytes or compression. Stop at capacity, never shrink the frozen windows.'),
        'proposal_needs_authorization':dict(local_model_preparation_cap_gib=136,
            local_conversion_tree_rss_target_gib=1,local_available_physical_min_gib=8,
            server_model_storage_cap_gib=64, server_min_free_disk_gib=32,
            capture_address_space_candidate_gib=128,
            address_space_gate='First a tiny Pin program under this finite cap. If insufficient, reject; do not silently remove the limit.'),
        'unchanged_or_stricter_runtime_limits':dict(task_rss_plus_ram_cap_gib=8,
            cgroup_memory_high_gib=6,cgroup_memory_max_gib=7,cgroup_memory_swap_max_bytes=0,
            mem_available_min_gib=32,ram_workspace_max_mib=512,single_trace_cache_max_mib=384,
            local_trace_cap_gib=8, input_cpu=2, replay_cpu=6),
        'proposed_time_caps_not_existing_authorization':dict(tiny_pin_probe_seconds=30,
            small_compatibility_gate_minutes=30, model_conversion_hours=6,
            reference_32b_hours=2, capture_hours=6, preparation_and_first_capture_total_hours=24,
            resource_microbenchmark_not_run=True),
        'resource_arithmetic':dict(host_free_disk_gib=host['project_disk_free']/GIB,
            remaining_disk_after_full_64gib_allowance=host['project_disk_free']/GIB-64,
            min_start_disk_gib=64+32,
            host_memory_available_gib=host['mem']['MemAvailable']/GIB,
            remaining_available_if_8gib_consumed=host['mem']['MemAvailable']/GIB-8,
            projection_payload_three_passes_gib=3*pass_bytes/GIB,
            minimum_seconds_for_payload_three_passes_at_mib_s={str(rate):3*pass_bytes/(rate*2**20) for rate in [50,100,200]},
            note='Read-time arithmetic is neither a disk benchmark nor a total-time prediction; repeated faults, prefill traversal, reference gate and compression add cost.'),
        'validation':dict(w1_is_subset_of_w4=True,predeclared_selected_layers_unchanged=True,
            token_boundary_history_kept=True, no_layer_aliasing=True,
            capture_or_model_executed=False, policy_sha256=hashlib.sha256(POLICY.read_bytes()).hexdigest()),
    }
    assert result['resource_arithmetic']['remaining_disk_after_full_64gib_allowance']>=32
    (OUT/'PLAN.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('warmup1','warmup4')},indent=2))


if __name__=='__main__':
    main()
