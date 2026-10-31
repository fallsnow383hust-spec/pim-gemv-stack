import datetime
import hashlib
import json
import math
from pathlib import Path

REPO = Path('C:/pim_gemv')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def audit(stage):
    p = REPO / 'reports' / stage
    manifest = read(p / 'mirror-manifest.json')
    checkpoint = read(p / 'CHECKPOINT.json')
    validation = read(p / 'validation.json')
    hashes = []
    for rel, record in manifest.items():
        path = p / 'evidence' / rel
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        assert digest == record['sha256'], (stage, rel)
        assert len(raw) == record['bytes'], (stage, rel, 'length')
        hashes.append({'path': rel, 'bytes': len(raw), 'sha256': digest})
    rows = validation['rows']
    assert len({r['label'] for r in rows}) == len(rows)
    completed = {r['label']: r for r in checkpoint['state']['completed']}
    assert set(completed) == {r['label'] for r in rows}
    resources = []
    for row in rows:
        folder = p / 'evidence/runs' / row['label']
        result = read(folder / 'result.json')
        assert result['status'] == 'validated' and result['all_children_reaped']
        assert hashlib.sha256((folder / 'result.json').read_bytes()).hexdigest() == completed[row['label']]['result_sha256']
        for name, key in [('output.json', 'output_sha256'), ('producer.json', 'producer_sha256'), ('config.json', 'config_sha256')]:
            assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == result[key]
        rc_keys = ('producer_returncode', 'simulator_returncode') if stage.startswith('stage541') else ('producer_rc', 'simulator_rc')
        assert all(result[k] == 0 for k in rc_keys)
        assert result['binary_sha256'] == 'a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe'
        resource_file = folder / 'resources.jsonl'
        if resource_file.exists():
            resources.extend(json.loads(line) for line in resource_file.read_text().splitlines() if line)
    resource_summary = validation.get('resource_validation')
    if resources:
        for s in resources:
            assert s['available_memory_bytes'] >= 32 * 1024**3
            assert s['aggregate_rss_bytes'] + s['ram_workspace_bytes'] < 8 * 1024**3
            assert s['ram_workspace_bytes'] < 512 * 1024**2
            assert all(x.get('VmSwap', 0) == 0 and x.get('VmSize', 0) < 12 * 1024**3 for x in s['processes'].values())
        resource_summary = {
            'scope': 'completed replay resource samples only; does not cover later archive waiting',
            'samples': len(resources), 'all_passed': True,
            'min_available_gib': min(s['available_memory_bytes'] for s in resources) / 1024**3,
            'max_rss_ram_gib': max(s['aggregate_rss_bytes'] + s['ram_workspace_bytes'] for s in resources) / 1024**3,
            'max_ram_mib': max(s['ram_workspace_bytes'] for s in resources) / 1024**2,
        }
    additive = ('cycles', 'independent_pim_walks', 'walk_cycles', 'merged_pim_waiters', 'merged_pim_walk_path',
                'pim_l1_tag_misses', 'pim_l1_effective_misses', 'pim_stlb_tag_misses', 'pim_stlb_effective_misses')
    estimates = validation['estimates']
    if stage.startswith('stage542'):
        assert len(rows) == 180 and len(estimates) == 32
        for model in {r['model'] for r in rows}:
            assert sum(r['model'] == model and not r['gate'] for r in rows) == 44
        for e in estimates:
            plan = read(p / 'prepared' / (e['model'] + '.json'))['plan']
            for key in additive:
                total = 0
                for unit in plan['units']:
                    row = next(r for r in rows if (r['model'], r['unit'], r['warmup_iterations'], r['case']) ==
                               (e['model'], unit['name'], e['warmup_iterations'], e['case']))
                    total += unit['expansion_factor'] * row[key]
                assert math.isclose(total, e[key], rel_tol=1e-14, abs_tol=1e-8), (e['model'], key)
            assert math.isclose(e['ipc'], e['retired'] / e['cycles'], rel_tol=1e-14)
            if e['independent_pim_walks']:
                assert math.isclose(e['mean_walk_cycles'], e['walk_cycles'] / e['independent_pim_walks'], rel_tol=1e-14)
            else:
                assert e['mean_walk_cycles'] is None
    by_model = []
    for model in sorted({r['model'] for r in rows}):
        full = [r for r in rows if r['model'] == model and r['unit'] == 'full']
        es = [e for e in estimates if e['model'] == model]
        baseline_es = [e for e in es if e['case'] == 'baseline']
        failed = []
        for e in es:
            ref = next(r for r in full if r['case'] == e['case'])
            failed_keys = [k for k, val in e.items() if k.endswith('_gate') and val is False]
            if failed_keys:
                failed.append({'case': e['case'], 'warmup': e.get('warmup_iterations', e.get('warmup_layers')),
                               'failed': failed_keys, 'full_reduction_pct': 100 * ref['cycle_reduction'],
                               'sample_reduction_pct': 100 * e['cycle_reduction'],
                               'reduction_error_pp': e.get('reduction_error_pp', e.get('reduction_error_percentage_points'))})
        by_model.append({
            'model': model, 'formal_cases': sum(r['model'] == model and not completed[r['label']]['gate'] for r in rows),
            'full_reference': full, 'weighted_estimate_count': len(es), 'failed_checks': failed,
            'calibration_passed': bool(es) and not failed,
            'max_cycle_error_pct': 100 * max(abs(e['cycle_relative_error']) for e in es) if es else None,
            'max_reduction_error_pp': max(abs(e.get('reduction_error_pp', e.get('reduction_error_percentage_points'))) for e in es) if es else None,
            'max_baseline_l1_mpki_error_pct': 100 * max(abs(e['pim_l1_tag_misses_mpki_relative_error']) for e in baseline_es) if baseline_es else None,
            'max_baseline_stlb_mpki_error_pct': 100 * max(abs(e['pim_stlb_tag_misses_mpki_relative_error']) for e in baseline_es) if baseline_es else None,
            'max_baseline_walk_latency_error_pct': 100 * max(abs(e['mean_walk_cycles_relative_error']) for e in baseline_es) if baseline_es else None,
        })
    out = {'observed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'queue_status': checkpoint['state']['status'], 'validated_formal': sum(not x['gate'] for x in completed.values()),
           'validated_gates': sum(x['gate'] for x in completed.values()), 'small_files_verified': len(hashes),
           'small_bytes_verified': sum(x['bytes'] for x in hashes), 'resources': resource_summary, 'models': by_model,
           'source_checks': hashes, 'weighted_estimates': estimates, 'no_simulations_restarted': True}
    write(p / 'milestones/audit-20261031.json', out)
    print(json.dumps({k: v for k, v in out.items() if k not in ('source_checks', 'weighted_estimates', 'models')}, ensure_ascii=False))


for stage in ('stage541-layer-sampling', 'stage542-science-sampling'):
    audit(stage)
