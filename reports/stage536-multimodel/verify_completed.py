"""Verify downloaded Stage536 accounting, paired configurations and arithmetic."""
import argparse
import ast
import copy
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BINARY_SHA = '0561d792a3e6f8ccec3917dd0bb4e2a0ce8b6690d650a1611d0fd71bbe38f565'
MMU_SHA = '2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def close(actual, expected):
    if isinstance(expected, dict):
        for key, value in expected.items():
            close(actual[key], value)
    elif isinstance(expected, float):
        assert math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-14), (actual, expected)
    else:
        assert actual == expected, (actual, expected)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--evidence', required=True)
    p.add_argument('--output', required=True)
    a = p.parse_args()
    evidence = (ROOT / a.evidence).resolve()
    output = (ROOT / a.output).resolve()
    assert evidence.parent == output.parent == ROOT and not output.exists()
    hashes = read(evidence / 'DOWNLOADED_SHA256.json')
    assert all((evidence / rel).resolve().is_relative_to(evidence) and
               sha(evidence / rel) == digest for rel, digest in hashes.items())
    collection = read(evidence / 'COLLECTION.json')
    manifest = read(evidence / 'manifest.json')
    state = read(evidence / 'state.json')
    model = evidence / 'model'
    contract = read(model / 'contract.json')
    conversion = read(model / 'capture/conversion.json')
    layout = read(model / 'layout-identity.json')
    assert contract == manifest['models'][collection['model']]['contract']
    assert manifest['binary_sha256'] == BINARY_SHA and sha(model / 'mmu.cfg') == MMU_SHA
    assert manifest['warmup'] == manifest['measured'] == 1 and not manifest['full_8p8']
    assert [w['phase'] for w in conversion['decode_windows']] == ['warmup', 'measured']
    assert conversion['pim_instructions'] == 2 * contract['tiles_per_decode']
    assert read(model / 'capture/validation.json')['status'] == 'passed'
    assert conversion['native_pim_validation']['status'] == 'passed'
    capture = read(model / 'capture/capture-check.json')
    assert capture['same_input_shape_coverage'] and capture['decode_windows'] == 2
    assert capture['pim_instructions'] == conversion['pim_instructions']
    assert capture['pim_invocations'] == 2 * contract['gemv_calls_per_decode']
    work = read(model / 'capture/workload.json')
    assert work['passed'] and work['completed_decode_tokens'] == 2
    assert work['warmup_decode_tokens'] == work['measured_decode_tokens'] == 1
    assert work['context_capacity'] == 256 and work['threads'] == 1 and work['kv_cache_type'] == 'f32'
    assert work['prompt_token_ids'] == contract['prompt_token_ids']
    assert work['decode_input_token_ids'] == contract['teacher_token_ids'][:2]
    source = evidence / 'validation-source.py'
    source_key = '/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage535-llm-oracle-v1-driver-source/campaign.py'
    assert sha(source) == manifest['frozen_tools'][source_key]
    # Execute only the frozen accounting validator, never its campaign entrypoint.
    tree = ast.parse(source.read_text(encoding='utf-8'))
    funcs = [node for node in tree.body if isinstance(node, ast.FunctionDef)
             and node.name in ('require', 'check_summary')]
    assert len(funcs) == 2
    namespace = {}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(source), 'exec'), namespace)
    cases = collection['cases']
    results = read(model / 'results.json')
    if state['status'] == 'completed':
        assert state['validated_cases'] == 7 * len(manifest['models'])
        completed = set(results)
        assert completed == set(manifest['cases'])
    else:
        completed = set(state['completed'][collection['model']])
    assert cases[0] == 'baseline' and set(cases) == completed
    rows = []
    baseline_config = read(model / 'replays/baseline/config.json')
    baseline = read(model / 'replays/baseline/replay.json')['summary']
    n = conversion['total_instructions'] - conversion['measurement_begin_event_seq']
    base_cycles = baseline['measurement']['cycles']
    invariant = None
    for case in cases:
        directory = model / 'replays' / case
        s = read(directory / 'replay.json')['summary']
        m = s['measurement']
        assert read(directory / 'validation.json')['status'] == 'passed'
        namespace['check_summary'](s, conversion, case)
        expected = copy.deepcopy(baseline_config)
        if case != 'baseline':
            expected['physical_layout']['manifest_in'] = expected['physical_layout'].pop('manifest_out')
        if case in ('pim_l1', 'pim_stlb', 'pim_pwc'):
            expected['pim']['pim_perfect_' + case.removeprefix('pim_')] = True
            if case != 'pim_pwc':
                expected['pim']['tlb_oracle_normal_lookup'] = True
        elif case.startswith('pte_'):
            target = case.removeprefix('pte_')
            expected['pim'].update(pim_pte_cache_hit=target,
                                  pim_all_pte_hit_latency={'l1d': 4, 'l2': 14, 'llc': 40}[target])
        assert read(directory / 'config.json') == expected, case + ' config differs'
        owners = m['translation_accounting']['by_owner']
        row = dict(case=case, cycles=m['cycles'], retired=n, ipc=n/m['cycles'],
                   simulated_ms=m['cycles']/2e6, pim_instructions=m['pim_instructions'],
                   cpu_requests=owners['cpu']['requests'], data_requests=m['data_requests'],
                   layout_sha256=s['physical_layout']['layout_sha256'],
                   full_ordering_footprint_ranges=m['stage522']['full_ordering_footprint_ranges'],
                   speedup=base_cycles/m['cycles'], cycle_reduction=1-m['cycles']/base_cycles,
                   ipc_speedup=(n/m['cycles'])/(n/base_cycles))
        paired = tuple(row[k] for k in ('retired', 'pim_instructions', 'cpu_requests', 'data_requests',
                                       'full_ordering_footprint_ranges', 'layout_sha256'))
        if invariant is None:
            invariant = paired
        assert paired == invariant and row['layout_sha256'] == layout['layout_sha256']
        assert m['pim_instructions'] == contract['tiles_per_decode']
        supplements = {}
        for label, keys in [('cpu', ['cpu']), ('pim', ['pim_matrix', 'pim_vector', 'pim_other'])]:
            owners_selected = [owners[k] for k in keys]
            count = lambda key: sum(v[key] for v in owners_selected)
            walks = count('completed_walks')
            group = dict(independent_walks=walks, ptw_pki=walks*1000/n,
                         mean_walk_cycles=count('walk_cycles')/walks if walks else None,
                         merged_waiters=count('merged'), walk_path_requests=count('walk_path'),
                         pte_transactions={level: sum(v['pte_transactions'][level] for v in owners_selected)
                                           for level in owners_selected[0]['pte_transactions']})
            for level in ('l1', 'stlb'):
                for kind, field in [('tag', 'tag_misses'), ('effective', 'effective_misses')]:
                    group[level+'_'+kind+'_miss_mpki'] = sum(v[level][field] for v in owners_selected)*1000/n
            assert group['walk_path_requests'] == walks + count('merged_walk_path')
            supplements[label] = dict(merged_walk_path_waiters=count('merged_walk_path'),
                                      walk_cycles=count('walk_cycles'),
                                      raw_l1_tag_misses=sum(v['l1']['tag_misses'] for v in owners_selected),
                                      raw_stlb_tag_misses=sum(v['stlb']['tag_misses'] for v in owners_selected))
            row[label] = group
        published = read(directory / 'results.json')
        assert published == results[case]
        close(published, {k: v for k, v in row.items() if k != 'case'})
        row.update(supplemental_counts=supplements, host_wall_seconds=published['host_wall_seconds'])
        rows.append(row)
    report = dict(status='passed', model=collection['model'], layers=contract['layers'],
                  scope='full-layer BF16, F32 KV, context256, one application thread, 1 warmup + 1 measured decode',
                  snapshot_at=state['at'], validated_cases=len(rows), expected_cases=7,
                  completed_cases=cases, remaining_cases=[c for c in manifest['cases'] if c not in cases],
                  full_trace_instructions=conversion['total_instructions'], measured_retired=n,
                  measured_pim_instructions=contract['tiles_per_decode'], source_identity=dict(
                      binary_sha256=BINARY_SHA, mmu_sha256=MMU_SHA, validator_sha256=sha(source),
                      layout_identity=layout, downloaded_manifest_sha256=sha(evidence/'DOWNLOADED_SHA256.json')),
                  verification=dict(downloaded_files=len(hashes), byte_hashes=True, accounting=True,
                                    paired_configuration_differences_only=True, own_baseline_only=True,
                                    independent_raw_count_arithmetic=True, frozen_driver_identity=collection['driver_identity_verified']),
                  evidence_directory=evidence.name, evidence_file_sha256=hashes, results=rows,
                  metric_note='MPKI denominator is measured retired CPU plus PIM instructions; natural tag misses differ from effective Oracle misses. Walk latency is not critical-path loss. No steady-state claim.')
    output.write_bytes((json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode())
    print(json.dumps(dict(status='passed', output=str(output), cases=len(rows),
                          results=[{k:r[k] for k in ('case','cycles','cycle_reduction','speedup','ipc')} for r in rows])))


if __name__ == '__main__':
    main()
