"""Offline final audit of small evidence only; never reads traces or launches jobs."""
import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from input_contract import TRANSPORT_SHA256, fingerprint
from validate_case import validate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPORT = ROOT / 'reports/stage541-layer-sampling'
BINARY = 'a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    assert Path(args.output).name == args.output and args.output.endswith('.json')
    destination = REPORT / 'milestones' / args.output
    assert not destination.exists(), 'Preserve previous audits'
    sources = {}

    def read(path):
        data = path.read_bytes()
        sources[path.relative_to(ROOT).as_posix()] = {
            'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        return json.loads(data)

    remote = read(REPORT / 'milestones/final-remote-evidence-20261101.json')
    policy = read(REPORT / 'POLICY.json')
    collector = read(REPORT / 'validation.json')
    settings = {model: read(REPORT / (model + '-settings.json'))
                for model in policy['actual_models_this_round']}
    for model, setting in settings.items():
        plan = read(REPORT / (model + '-plan.json'))
        canonical = json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()
        assert hashlib.sha256(canonical).hexdigest() == policy['plans_sha256'][model]
        assert plan == setting['plan']
        assert sum(u['represented_instructions'] for u in plan['units']) == plan['full']['instructions']
        assert hashlib.sha256((REPORT / (model + '-settings.json')).read_bytes()).hexdigest() == remote['metadata'][model + '-settings.json']['sha256']
    assert remote['metadata']['stream_native.py']['sha256'] == TRANSPORT_SHA256
    assert hashlib.sha256((HERE / 'stream_native.py').read_bytes()).hexdigest() == TRANSPORT_SHA256
    assert not remote['task_processes'] and not any(p['same_identity'] for p in remote['processes'])
    for relative, expected in remote['files'].items():
        path = REPORT / 'evidence' / relative
        assert path.is_relative_to(REPORT / 'evidence/runs')
        data = path.read_bytes()
        assert len(data) == expected['bytes'] and hashlib.sha256(data).hexdigest() == expected['sha256'], relative

    rows, raw = {}, {}
    resource_count, minimum, peak, max_ram, max_as = 0, 2**64, 0, 0, 0
    for record in remote['state']['completed']:
        label = record['label']
        folder = REPORT / 'evidence/runs' / label
        result = read(folder / 'result.json')
        output = read(folder / 'output.json')
        producer = read(folder / 'producer.json')
        config = read(folder / 'config.json')
        assert result['status'] == 'validated' and result['all_children_reaped']
        assert result['producer_returncode'] == result['simulator_returncode'] == 0
        assert result['binary_sha256'] == BINARY and result['seconds'] <= result['limits']['seconds']
        assert hashlib.sha256((folder / 'result.json').read_bytes()).hexdigest() == record['result_sha256']
        for name, key in [('output.json', 'output_sha256'), ('producer.json', 'producer_sha256'), ('config.json', 'config_sha256')]:
            assert sources[(folder / name).relative_to(ROOT).as_posix()]['sha256'] == result[key]
        assert config['pim']['pim_address_mode'] == 'full_pages'
        backend = config['pim']['bounded_backend']
        assert backend['groups'] == 2 and backend['compute_cycles'] == 96 and backend['result_bytes'] == 128
        assert producer['job'] == result['job']
        row = validate(output, settings[result['model']], result['job'], result['case'])
        row['normalized_plain_sha256'] = producer['normalized_plain_sha256']
        assert row == result['metrics']
        row['semantic_input_identity_sha256'], row['instruction_body_bytes'] = fingerprint(settings[result['model']], producer)
        row['label'] = label
        rows[label] = row
        measurement = output['summary']['measurement']
        owners = measurement['translation_accounting']['by_owner']
        pim = [owners[key] for key in ('pim_matrix', 'pim_vector', 'pim_other')]
        values = dict(cycles=measurement['cycles'], retired=measurement['retired'],
                      pim_instructions=measurement['pim_instructions'],
                      independent_pim_walks=sum(p['completed_walks'] for p in pim),
                      walk_cycles=sum(p['walk_cycles'] for p in pim),
                      merged_pim_waiters=sum(p['merged'] for p in pim),
                      merged_pim_walk_path=sum(p['merged_walk_path'] for p in pim))
        for level in ('l1', 'stlb'):
            for kind in ('tag_misses', 'effective_misses'):
                values[f'pim_{level}_{kind}'] = sum(p[level][kind] for p in pim)
        raw[label] = values
        if record['gate']:
            expected = read(REPORT / (result['model'] + '-expected.json'))
            assert expected['measurement'] == measurement
        for line in (folder / 'resources.jsonl').read_text().splitlines():
            sample = json.loads(line)
            resource_count += 1
            memory = sample['aggregate_rss_bytes'] + sample['ram_workspace_bytes']
            assert sample['available_memory_bytes'] >= 32 * 1024**3
            assert memory < 8 * 1024**3 and sample['ram_workspace_bytes'] < 512 * 1024**2
            for process in sample['processes'].values():
                assert process.get('VmSwap', 0) == 0 and process.get('VmSize', 0) <= 12 * 1024**3
                max_as = max(max_as, process.get('VmSize', 0))
            minimum = min(minimum, sample['available_memory_bytes'])
            peak = max(peak, memory)
            max_ram = max(max_ram, sample['ram_workspace_bytes'])

    assert len(rows) == 122 and sum(r['unit'] != 'equivalence-gate' for r in rows.values()) == 120
    for row in rows.values():
        baseline = next(b for b in rows.values() if (b['model'], b['unit'], b['warmup_layers'], b['case']) ==
                        (row['model'], row['unit'], row['warmup_layers'], 'baseline'))
        for key in ('semantic_input_identity_sha256', 'layout_sha256', 'retired', 'pim_instructions', 'pim_translation_requests', 'cpu_translation_requests'):
            assert row[key] == baseline[key], (row['label'], key)
        row['cycle_reduction'] = 1 - row['cycles'] / baseline['cycles']
        row['speedup'] = baseline['cycles'] / row['cycles']

    estimates, contributions = [], []
    for model, setting in settings.items():
        plan = setting['plan']
        for warm in policy['warmup_layers']:
            totals = {}
            for case in policy['cases']:
                full = raw[f'{model}-full-{case}']
                total = {key: Fraction(0) for key in full}
                for unit in plan['units']:
                    label = f"{model}-{unit['name']}-w{warm}-{case}"
                    values = raw[label]
                    assert values['retired'] == unit['instructions']
                    factor = Fraction(unit['represented_instructions'], unit['instructions'])
                    assert float(factor) == unit['expansion_factor']
                    for key, value in values.items():
                        total[key] += factor * value
                    contributions.append(dict(label=label, factor_numerator=factor.numerator,
                                              factor_denominator=factor.denominator, raw=values))
                assert total['retired'] == plan['full']['instructions']
                assert total['pim_instructions'] == plan['full']['expected_pim']
                assert all(v.denominator == 1 for v in total.values())
                totals[case] = {k: int(v) for k, v in total.items()}
                e = dict(model=model, warmup_layers=warm, case=case, **totals[case])
                e['ipc'] = e['retired'] / e['cycles']
                e['mean_walk_cycles'] = e['walk_cycles'] / e['independent_pim_walks'] if e['independent_pim_walks'] else None
                for level in ('l1', 'stlb'):
                    for kind in ('tag_misses', 'effective_misses'):
                        key = f'pim_{level}_{kind}'
                        e[key + '_mpki'] = 1000 * e[key] / e['retired']
                e['full_reference_cycles'] = full['cycles']
                e['cycle_relative_error'] = e['cycles'] / full['cycles'] - 1
                e['cycle_reduction'] = 1 - e['cycles'] / totals['baseline']['cycles']
                e['speedup'] = totals['baseline']['cycles'] / e['cycles']
                e['full_cycle_reduction'] = 1 - full['cycles'] / raw[f'{model}-full-baseline']['cycles']
                e['reduction_error_percentage_points'] = 100 * (e['cycle_reduction'] - e['full_cycle_reduction'])
                gates = policy['gates']
                e['cycle_gate'] = abs(e['cycle_relative_error']) <= gates['cycle_relative_error_max']
                threshold = min(.005, max(.0005, .2 * abs(e['full_cycle_reduction'])))
                e['reduction_error_limit_percentage_points'] = 100 * threshold
                e['reduction_error_gate'] = abs(e['cycle_reduction'] - e['full_cycle_reduction']) <= threshold
                neutral = abs(e['full_cycle_reduction']) < gates['neutral_resolution']
                e['effect_resolution'] = 'unresolved/neutral' if neutral else 'resolved for calibration comparison'
                e['sign_gate'] = abs(e['cycle_reduction']) < gates['neutral_resolution'] if neutral else e['cycle_reduction'] * e['full_cycle_reduction'] > 0
                for key in ('pim_l1_tag_misses_mpki', 'pim_stlb_tag_misses_mpki', 'mean_walk_cycles'):
                    reference = rows[f'{model}-full-{case}'][key]
                    e[key + '_relative_error'] = e[key] / reference - 1 if reference else None
                if case == 'baseline':
                    e['mpki_gate'] = all(abs(e[k + '_relative_error']) <= gates['baseline_pim_mpki_relative_error_max']
                                         for k in ('pim_l1_tag_misses_mpki', 'pim_stlb_tag_misses_mpki'))
                    e['walk_latency_gate'] = abs(e['mean_walk_cycles_relative_error']) <= gates['baseline_mean_walk_latency_relative_error_max']
                expected = next(x for x in collector['estimates'] if (x['model'], x['warmup_layers'], x['case']) == (model, warm, case))
                for key, value in e.items():
                    if key in expected:
                        if isinstance(value, (int, float)):
                            assert math.isclose(value, expected[key], rel_tol=1e-12, abs_tol=1e-9), (key, value, expected[key])
                        else:
                            assert value == expected[key]
                estimates.append(e)

    assert len(estimates) == 16 and collector['all_formal_cases_complete']
    failures = [dict(model=e['model'], warmup_layers=e['warmup_layers'], case=e['case'],
                     failed_gates=[k for k, v in e.items() if k.endswith('_gate') and not v])
                for e in estimates if any(not v for k, v in e.items() if k.endswith('_gate'))]
    audit = dict(schema='stage541-final-independent-audit-v1', time_utc=datetime.now(timezone.utc).isoformat(),
                 formal_cases=120, equivalence_gates=2, source_files=sources,
                 remote_files_verified=len(remote['files']), ended_process_identities=len(remote['processes']),
                 resource_samples=resource_count, min_available_gib=minimum / 1024**3,
                 max_rss_plus_ram_gib=peak / 1024**3, max_ram_mib=max_ram / 1024**2,
                 max_process_as_gib=max_as / 1024**3, process_swap_bytes=0,
                 rows=list(rows.values()), contributions=contributions, estimates=estimates,
                 calibration_failures=failures, collector_estimates_match=True,
                 method='Independent exact rational expansion of raw output counters; ratios only after sums',
                 large_inputs_read_or_hashed=False, experiment_definition_changed=False)
    with destination.open('x', encoding='utf-8') as handle:
        handle.write(json.dumps(audit, indent=2) + '\n')
    print(json.dumps({k: v for k, v in audit.items() if k not in ('source_files', 'rows', 'contributions', 'estimates')}, indent=2))


if __name__ == '__main__':
    main()
