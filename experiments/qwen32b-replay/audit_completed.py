"""Audit one completed replay offline; retain counters without rerunning simulation."""
import argparse
import csv
import hashlib
import json
import math
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'experiments/stage541-layer-sampling'),
                str(ROOT / 'experiments/qwen32b-replay-metrics')]
from validate_case import validate
from collect_metrics import validate_counts

COUNT_NAMES = ('requests', 'first_demand_since_warmup', 'active_page_at_demand',
               'after_l1_eviction', 'after_stlb_eviction', 'l1_missed_waiters',
               'stlb_probes', 'stlb_hits', 'independent_walks', 'first_walks',
               'repeat_walks', 'merged_waiters', 'request_service_sum',
               'accepted_to_walk_sum', 'walk_to_mmu_finish_sum',
               'pte_callback_transactions', 'pte_service_level4_transactions',
               'pte_callback_consumers', 'retired_pim',
               'first_submit_to_translations_done_sum',
               'translation_only_entry_cycles', 'translation_and_raw_entry_cycles')
ROLES = {0: 'cpu', 1: 'pim_matrix', 2: 'pim_vector'}
ROW = struct.Struct('<16Q')

# This supplements the historical preparation-only contract; it does not rewrite it.
OBSERVER_COVERAGE = {
    'window_breakdown': dict(state='present_for_this_roi',
                            evidence='job.json, output.json, observer-counts.csv',
                            limit='Remaining ROI/warmup cases are separate, pending results.'),
    'latency_histograms': dict(state='present',
                               evidence='observer.json exact_bins and independent-audit.json',
                               limit='Nearest-rank quantiles retain the recorded cohort and scope.'),
    'tail_share': dict(state='present', evidence='observer.json critical and last_tied histograms',
                       limit='All tied final pages are counted; these are not net global lost cycles.'),
    'eviction_reuse': dict(state='partial', evidence='observer.json eviction and revisit histograms',
                           limit='Per-level aggregates cover all demand roles. Unique victim pages and per-role revisit histograms were not recorded; first next-demand clears the pending flag.'),
    'stride_locality': dict(state='present_for_frozen_4kib', evidence='observer.json strides',
                            limit='Demand, actual L1-miss transition and walker-start streams; PC/role and intra/inter-instruction split. No 2MiB run exists.'),
    'conflict_burst': dict(state='partial', evidence='observer-counts.csv, independent-audit.json',
                           limit='GEMV/reduction-round/role counters and first/repeat history exist; output-group aggregation and until-refill post-eviction state were not exported.'),
    'walk_witness': dict(state='present_for_independent_walk_owners', evidence='walk-events.bin',
                         limit='Stable owner IDs and timestamps; not all merged waiters or resource-occupant causal edges.'),
    'observer_equivalence': dict(state='passed_small_gate',
                                 evidence='gate-evidence/gate-verification.json',
                                 limit='16K real-record equality gate; no second full ROI baseline was run.'),
    'paired_effect': dict(state='not_run', evidence=None,
                          limit='This authorized matrix contains baseline cases only; no optimization speedup is inferred.')}


def load(path):
    assert path.is_file() and path.stat().st_size < 8 * 1024**2, path
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while block := f.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def distribution(bins):
    bins = sorted((int(v), int(n)) for v, n in bins if n)
    assert all(v >= 0 and n > 0 for v, n in bins)
    count = sum(n for _, n in bins)
    total = sum(v * n for v, n in bins)
    result = dict(count=count, sum=total, mean=total / count if count else None,
                  maximum=bins[-1][0] if bins else None)
    for q in (50, 95, 99):
        target = math.ceil(count * q / 100)
        cumulative = 0
        result[f'p{q}_nearest_rank'] = None
        for value, n in bins:
            cumulative += n
            if cumulative >= target:
                result[f'p{q}_nearest_rank'] = value
                break
    return result


def audit(directory, settings):
    result = load(directory / 'result.json')
    output = load(directory / 'output.json')
    obs = load(directory / 'observer.json')
    job = load(directory / 'job.json')
    producer = load(directory / 'producer.json')
    assert result['status'] == 'validated' and result['simulator_returncode'] == 0
    assert producer['status'] == 'complete'
    assert job in settings['jobs'] and job['case'] == 'baseline'
    assert load(directory / 'config.json') == settings['config']
    assert result['simulator_sha256'] == settings['_expected_simulator_sha256']
    assert result['mmu_sha256'] == settings['mmu_sha256']
    for name, sha in load(directory / 'sha256.json').items():
        assert name == Path(name).name and digest(directory / name) == sha, name
    metrics = validate(output, settings, job, 'baseline')
    validate_counts(output['summary'])
    assert metrics == load(directory / 'metrics.json') == result['metrics']
    assert producer['emitted'] == job['end'] - job['warmup_begin'] + int(
        job['end'] < settings['plan']['source_total'])
    assert producer['counts']['measured_pim'] == job['expected_pim']
    assert producer['counts']['measured_cpu'] == job['end'] - job['begin'] - job['expected_pim']
    assert obs['retired_pim'] == obs['critical'].get('instructions', 0) == job['expected_pim']

    roles = defaultdict(lambda: [0] * len(COUNT_NAMES))
    for row in obs['rows']:
        assert len(row['counts']) == len(COUNT_NAMES)
        for i, value in enumerate(row['counts']):
            roles[row['key'][2]][i] += value
    owners = output['summary']['measurement']['translation_accounting']['by_owner']
    for role, name in ROLES.items():
        c, owner = roles[role], owners[name]
        assert c[0] == owner['requests'] and c[8] == owner['completed_walks']
        assert c[8] == c[9] + c[10] and c[11] == owner['merged']
        assert c[6] == owner['stlb']['probes'] and c[7] == owner['stlb']['effective_hits']
        assert c[14] == owner['walk_cycles']
    assert roles[3][18] == job['expected_pim']

    histograms = {}
    for name, hist in obs['histograms'].items():
        values = distribution(hist['exact_bins'])
        assert (values['count'], values['sum']) == (hist['count'], hist['sum']), name
        assert len(dict(hist['exact_bins'])) == len(hist['exact_bins']), name
        histograms[name] = values
    for i, (events, revisited, censored) in enumerate(obs['eviction']):
        assert events == revisited + censored
        assert histograms.get(f'eviction_revisit_level{i}', {}).get('count', 0) == revisited

    path = directory / 'walk-events.bin'
    assert path.stat().st_size == obs['walk_rows'] * ROW.size < 128 * 1024**2
    event_ids, seen_pages = set(), set()
    raw_hist = defaultdict(Counter)
    per_role, per_cohort = defaultdict(Counter), defaultdict(Counter)
    warmup = job['begin'] - job['warmup_begin']
    with path.open('rb') as f:
        while block := f.read(ROW.size * 4096):
            assert len(block) % ROW.size == 0
            for row in ROW.iter_unpack(block):
                op, tag, instruction, pc, asid, vpn, shift, role = row[:8]
                accepted, l1, stlb, admission_start, enqueued, started, done, first = row[8:]
                assert op not in event_ids and asid == 1 and shift == 12 and role in ROLES
                assert warmup < instruction <= job['end'] - job['warmup_begin']
                assert accepted <= l1 <= stlb <= admission_start <= enqueued <= started <= done
                assert first in (0, 1) and (not first or vpn not in seen_pages)
                event_ids.add(op)
                seen_pages.add(vpn)
                durations = dict(accepted_to_walker=started-accepted,
                                 walker_to_mmu_finish=done-started,
                                 ptw_admission=enqueued-admission_start,
                                 ptw_queue=started-enqueued)
                for key, value in durations.items():
                    raw_hist[key][value] += 1
                    per_role[role][key] += value
                per_role[role]['rows'] += 1
                per_role[role]['first'] += first
                cohort = f'{ROLES[role]}.' + ('first' if first else 'repeat')
                per_cohort[cohort]['rows'] += 1
                for key, value in durations.items():
                    per_cohort[cohort][key] += value
    assert len(event_ids) == obs['walk_rows'] == sum(roles[role][8] for role in ROLES)
    for key, bins in raw_hist.items():
        assert sorted(map(list, bins.items())) == sorted(obs['histograms'][key]['exact_bins']), key
    for role in ROLES:
        c, raw = roles[role], per_role[role]
        assert (c[8], c[9], c[13], c[14]) == (
            raw['rows'], raw['first'], raw['accepted_to_walker'], raw['walker_to_mmu_finish'])
    return dict(status='passed', job=job['name'], simulated_again=False, metrics=metrics,
                observer_rows=len(obs['rows']), histogram_families=len(histograms),
                walk_rows=len(event_ids), histograms=histograms,
                role_totals={ROLES.get(k, 'pim_retirement'): dict(zip(COUNT_NAMES, v))
                             for k, v in roles.items()},
                walk_cohorts=dict(per_cohort), critical=obs['critical'], eviction=obs['eviction'],
                boundaries=[
                    'One baseline ROI with its frozen warmup; not a whole-model result.',
                    'First/repeat flags include warmup history; that history is not independently replayed here.',
                    'Entry/request latency sums overlap and are not global cycle loss.',
                    'Raw walker timestamps and histograms cross-check each other; resource-occupant causal edges are not exported.',
                    'Output-group identifiers are not separately aggregated in the observer rows.',
                    'No paired optimization speedup or numerical certification is inferred.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('settings', type=Path)
    parser.add_argument('jobs', type=Path)
    args = parser.parse_args()
    settings = load(args.settings)
    settings['jobs'] = load(args.jobs)
    settings['_expected_simulator_sha256'] = load(
        args.settings.parent / 'launch-evidence/build.json')['experiment']
    layout = args.settings.parent / 'layout-acceptance.json'
    if layout.exists():
        settings['expected_layout_sha256'] = load(layout)['layout_sha256']
    else:
        assert args.directory.name == 'layer-001-warm1', 'First accepted global layout receipt is required.'
    out = args.directory / 'independent-audit.json'
    assert not out.exists(), 'Audit exists; inspect it rather than duplicate it.'
    result = audit(args.directory, settings)
    out.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    (args.directory / 'observer-coverage.json').write_text(
        json.dumps(OBSERVER_COVERAGE, indent=2) + '\n', encoding='utf-8')
    with (args.directory / 'observer-counts.csv').open('x', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(('gemv_invocation', 'reduction_round', 'role', *COUNT_NAMES))
        for row in load(args.directory / 'observer.json')['rows']:
            writer.writerow((*row['key'], *row['counts']))
    print(json.dumps({k: result[k] for k in ('status', 'job', 'observer_rows', 'histogram_families', 'walk_rows')}))


if __name__ == '__main__':
    main()
