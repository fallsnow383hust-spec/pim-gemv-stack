#!/usr/bin/env python3
"""One additional bounded worker for same-native-trace prefetch comparisons.

Never recollect, crop, change model data, or modify the existing baseline job.
Absolute and comparative measurements are published only after accounting gates.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.run_stage511_suite import effects, validate
from scripts.run_stage513_replay import child_limits, digest, read, require, write

CASE_NAMES = ('atp_sbfp_filter_off', 'atp_sbfp_filter_on',
              'pc_stride_d4_filter_off', 'pc_stride_d4_filter_on')
LIMITATIONS = [
    'DeepSeek-R1-Distill-Qwen-1.5B, fixed teacher inputs, 1 warmup + 1 measured decode; not steady state.',
    'Strict model numeric gate failed; this is a fixed-trace translation diagnostic, not model-quality certification.',
    'Column-major BF16, F32 KV, 32x32 tiles, R4; PIM service fixed at 32 cycles, not calibrated hardware.',
    'Same v12 full CPU/PIM trace and synthetic 4-KiB physical map; no recapture or PIM-only cropping.',
    'Current ATP+SBFP is the repository multi-address adaptation, not a strict reproduction of the paper.',
    'PC-stride trains accepted subaddress VPNs at the same PC, NOT PC+operand-role byte-level matrix-base prediction.',
    'Filter-on rejects candidates on pages already listed by the triggering PIM instruction; filter-off permits them.',
    'Useful translation accuracy is (timely+late)/issued, not exact future matrix-base prediction accuracy.',
    'PIM-triggered predictions and PIM-consuming predictions are different cohorts; consumer groups can overlap.',
    'Resident prefetches are right-censored, not automatically wrong. Outcome cohorts include final prefetch drain.',
    'Oracle affects CPU and PIM jointly and retains submission ports; not a PIM-only or achievable prefetch speedup.',
    'Wait sums and resource-full cycles are not additive program-cycle losses; causal effects use matched total cycles.'
]


def profiles(base):
    require(base['translation_prefetch']['policy'] == 'none', 'not a no-prefetch baseline')
    require(base['translation_prefetch']['distance'] == 4, 'PC-stride d4 requires distance four')
    require(not base['pim']['ideal_translation'] and not base['pim']['perfect_l1'], 'baseline is an oracle')
    require(base['simulation']['summary_only'], 'bounded summary-only replay required')
    result = {}
    for name in CASE_NAMES:
        cfg = copy.deepcopy(base)
        cfg['translation_prefetch']['policy'] = 'atp_sbfp' if name.startswith('atp') else 'pc_stride'
        cfg['translation_prefetch']['suppress_known_pim_pages'] = name.endswith('_on')
        # No schema/scope/timing mutation: precisely these two policy fields vary.
        result[name] = cfg
    return result


def ratio(n, d):
    return n / d if d else None


def cohort_rates(outcomes, issued):
    useful = outcomes['timely'] + outcomes['late']
    return dict(issued=issued, outcomes=outcomes, useful_translation_accuracy=ratio(useful, issued),
                timely_per_issued=ratio(outcomes['timely'], issued),
                timeliness_among_useful=ratio(outcomes['timely'], useful))


def metrics(summary):
    m = summary['measurement']
    tokens = sum(w['phase'] == 'measured' for w in summary['decode_windows'])
    require(tokens > 0, 'empty measured decode window')
    result = copy.deepcopy(m)  # Preserve all CPU/PIM/PSC/queue/cache distributions.
    result['measured_tokens'] = tokens
    result['cycles_per_token'] = m['cycles'] / tokens
    f = m['prefetch']
    result['prefetch_rates'] = dict(all=cohort_rates(f['outcomes'], f['issued']),
        by_trigger={key: cohort_rates(f['outcomes_by_trigger'][key], value)
                    for key, value in f['issued_by_trigger'].items()},
        by_target_footprint={key: cohort_rates(f['outcomes_by_target_footprint'][key], value)
                            for key, value in f['issued_by_target_footprint'].items()})
    if summary['ideal_translation_oracle']:
        # The oracle does not probe any TLB. Do not publish fabricated miss rates
        # derived from completed-minus-hits by the legacy export.
        result['translation_probe_classification_applicable'] = False
        for group in [*result['translation'].values(), result['pim_matrix_base_translation']]:
            for key in list(group):
                if key.startswith(('l1_dtlb_', 'stlb_', 'prefetch_buffer_')):
                    group[key] = None
    else:
        result['translation_probe_classification_applicable'] = True
    return result


def accepted_summary(folder):
    check = folder / 'validation.json'
    if not check.exists() or read(check).get('status') != 'passed':
        return None
    return read(folder / 'replay.json')['summary']


def progress(folder, total):
    log = folder / 'replay.log'
    if not log.exists():
        return None
    with log.open('rb') as source:
        source.seek(max(0, log.stat().st_size - 8192))
        lines = source.read().decode('utf-8', errors='replace').splitlines()
    for line in reversed(lines):
        if line.startswith('STAGE511_PROGRESS '):
            try:
                value = json.loads(line.split(' ', 1)[1])
            except json.JSONDecodeError:  # Writer may be appending a checkpoint.
                continue
            value.update(total_instructions=total, retired_fraction=ratio(value['retired'], total),
                         scope='last logged checkpoint, not live exact position or a time estimate')
            return value
    return None


def summarize(out):
    out = Path(out)
    plan = read(out / 'manifest.json')
    baseline_root = Path(plan['baseline_root'])
    result = dict(schema='stage513-native-prefetch-results-v1', updated_at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                  status='running_or_pending', manifest=plan, limitations=LIMITATIONS, cases={})
    summaries = {}
    for name, folder in [('none', baseline_root / 'none'), ('ideal_translation', baseline_root / 'ideal_translation'),
                         *((n, out / n) for n in plan['cases'])]:
        summary = accepted_summary(folder)
        if summary is not None:
            cfg = read(folder / 'config.json')
            validate(summary, summary, cfg)
            summaries[name] = summary
            result['cases'][name] = dict(status='passed', metrics=metrics(summary),
                                         replay_sha256=digest(folder / 'replay.json'))
        else:
            state = folder / 'state.json'
            result['cases'][name] = read(state) if state.exists() else dict(status='pending_or_running')
            result['cases'][name]['progress'] = progress(folder, plan['total_instructions'])
    if 'none' in summaries:
        baseline = summaries['none']
        for name, summary in summaries.items():
            folder = baseline_root / name if name in ('none', 'ideal_translation') else out / name
            validate(summary, baseline, read(folder / 'config.json'))
            entry = result['cases'][name]
            entry['speedup_vs_none'] = baseline['measurement']['cycles'] / summary['measurement']['cycles']
            entry['effects_vs_none'] = effects(summary['measurement'], baseline['measurement'])
    result['filter_off_vs_on'] = {}
    for prefix in ('atp_sbfp', 'pc_stride_d4'):
        off, on = prefix + '_filter_off', prefix + '_filter_on'
        if off in summaries and on in summaries:
            result['filter_off_vs_on'][prefix] = effects(summaries[off]['measurement'], summaries[on]['measurement'])
    statuses = [x['status'] for x in result['cases'].values()]
    if all(s == 'passed' for s in statuses):
        result['status'] = 'completed'
    elif any(s == 'failed' for s in statuses):
        result['status'] = 'partial_failure'
    write(out / 'results.json', result)
    lines = ['# Stage 5.13: native pilot translation and prefetch comparison', '',
             '**Fixed-input 1+1 diagnostic only. Strict model numeric gate failed.**', '',
             '| Case | State | Measured cycles | Speedup vs none | PIM translation average |',
             '|---|---|---:|---:|---:|']
    for name, entry in result['cases'].items():
        if 'metrics' in entry:
            m = entry['metrics']
            speedup = entry.get('speedup_vs_none')
            lines.append(f"| {name} | passed | {m['cycles']} | {speedup:.6f} | "
                         f"{m['pim_critical_subaddress']['all_translation_cycles']['avg']:.3f} |"
                         if speedup is not None else f'| {name} | awaiting baseline | — | — | — |')
        else:
            lines.append(f"| {name} | {entry['status']} | — | — | — |")
    lines += ['', '## Interpretation rules', '', *('- ' + x for x in LIMITATIONS), '',
              'Full validated distributions and explicit rate denominators are in `results.json`.',
              'No performance outcome is inferred for pending, failed, or interrupted cases.', '']
    report = out / 'STAGE5_13_PREFETCH.md'
    temp = report.with_suffix('.tmp')
    temp.write_text('\n'.join(lines), encoding='utf-8')
    temp.replace(report)
    return result


def run(args):
    out, base_root = args.output.resolve(), args.baseline_root.resolve()
    out.mkdir(parents=True, exist_ok=False)
    base_plan = read(base_root / 'manifest.json')
    require(args.cpu in os.sched_getaffinity(0) and args.cpu != base_plan['cpu'], 'need a separate allowed CPU')
    require(shutil.disk_usage(out).free > 30 * 1024**3, 'need >30 GiB free disk')
    binary, mmu, trace = (Path(base_plan[k]) for k in ('binary', 'mmu', 'trace'))
    for key, path in [('binary', binary), ('mmu', mmu), ('trace', trace)]:
        require(digest(path) == base_plan[key + '_sha256'], key + ' changed since baseline launch')
    conversion = base_plan['conversion']
    require(conversion['schema'] == 'pim-mixed-trace-v12' and conversion['native_pim_validation']['status'] == 'passed',
            'accepted native trace required')
    configs = profiles(read(base_root / 'none/config.json'))
    plan = dict(schema='stage513-native-prefetch-plan-v1', baseline_root=str(base_root),
                baseline_manifest_sha256=digest(base_root / 'manifest.json'),
                baseline_config_sha256=digest(base_root / 'none/config.json'),
                trace=str(trace), trace_sha256=base_plan['trace_sha256'], binary=str(binary),
                binary_sha256=base_plan['binary_sha256'], mmu=str(mmu), mmu_sha256=base_plan['mmu_sha256'],
                strict_model_numeric_passed=base_plan['strict_numeric_passed'], formal_steady_state_claim=False,
                total_instructions=conversion['total_instructions'],
                cases=list(configs), additional_workers=1, cpu=args.cpu, per_case_timeout_seconds=args.timeout,
                per_case_address_space_gib=16, measured_tokens=sum(w['phase'] == 'measured' for w in conversion['decode_windows']),
                implicit_atp_sbfp_defaults=dict(fpq_entries=16, sampler_entries=64, fdt_threshold=100,
                                               atp_enable_init=0, atp_select1_init=0, atp_select2_init=0),
                script_sha256=digest(__file__), started_at=time.strftime('%Y-%m-%dT%H:%M:%S%z'))
    write(out / 'manifest.json', plan)
    for name, cfg in configs.items():
        folder = out / name
        folder.mkdir()
        write(folder / 'config.json', cfg)
        write(folder / 'state.json', dict(status='pending'))
    summarize(out)
    for name, cfg in configs.items():
        folder = out / name
        try:
            require(read(base_root / 'state.json')['status'] != 'failed', 'baseline/oracle chain failed; inspect before continuing')
            require(shutil.disk_usage(out).free > 30 * 1024**3, 'disk headroom exhausted')
            write(folder / 'state.json', dict(status='running', started_at=time.strftime('%Y-%m-%dT%H:%M:%S%z')))
            summarize(out)
            command = ['/usr/bin/time', '-v', '-o', str(folder / 'resources.txt'),
                       'timeout', '--signal=TERM', '--kill-after=30s', str(args.timeout) + 's',
                       'taskset', '-c', str(args.cpu), str(binary), str(folder / 'config.json'),
                       str(mmu), str(trace), str(folder / 'replay.json')]
            start = time.monotonic()
            with (folder / 'replay.log').open('x') as log:
                process = subprocess.Popen(command, stdout=log, stderr=log, preexec_fn=child_limits)
                write(folder / 'process.json', dict(pid=process.pid, command=command))
                rc = process.wait()
            require(rc == 0, f'simulator exit {rc}; partial result rejected')
            summary = read(folder / 'replay.json')['summary']
            require(summary['instructions'] == summary['retired'] == conversion['total_instructions'], 'lost instructions')
            require(summary['decode_windows'] == conversion['decode_windows'], 'changed decode windows')
            require(summary['measurement']['warmup_instructions'] == conversion['measurement_begin_event_seq'], 'changed warmup')
            require(summary['memory_ordering'] == cfg['pim']['memory_ordering'], 'wrong ordering')
            validate(summary, summary, cfg)
            wait_start = time.monotonic()
            while accepted_summary(base_root / 'none') is None:
                require(read(base_root / 'state.json')['status'] != 'failed', 'baseline failed')
                require(time.monotonic() - wait_start < args.timeout, 'baseline acceptance wait timed out')
                write(folder / 'state.json', dict(status='simulation_completed_awaiting_baseline'))
                summarize(out)
                time.sleep(30)
            checked = validate(summary, accepted_summary(base_root / 'none'), cfg)
            checked['host_elapsed_seconds_including_acceptance_wait'] = time.monotonic() - start
            write(folder / 'validation.json', checked)
            write(folder / 'state.json', dict(status='passed'))
            summarize(out)
        except Exception as error:
            write(folder / 'state.json', dict(status='failed', error=str(error)))
            summarize(out)
            raise
    result = summarize(out)
    write(out / 'suite-state.json', dict(status='prefetch_cases_completed', combined_report_status=result['status']))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    command = sub.add_parser('run')
    command.add_argument('--baseline-root', type=Path, required=True)
    command.add_argument('--output', type=Path, required=True)
    command.add_argument('--cpu', type=int, required=True)
    command.add_argument('--timeout', type=int, default=8 * 3600)
    command = sub.add_parser('summarize')
    command.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.action == 'run':
        require(args.timeout > 0, 'positive timeout required')
        run(args)
    else:
        print(json.dumps(dict(status=summarize(args.output)['status'])))
