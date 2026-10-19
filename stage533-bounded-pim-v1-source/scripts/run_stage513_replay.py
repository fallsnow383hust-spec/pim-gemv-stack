#!/usr/bin/env python3
"""Replay a completed native pilot: no prefetch, then a translation oracle.

Full CPU/PIM stream, bounded process memory/runtime, streaming summary only.
The numeric gate is reported separately and is never silently marked passed.
"""
import argparse
import copy
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.run_stage511_suite import validate


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    temp.replace(path)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def prepare(pilot, template):
    require((pilot / 'phase.txt').read_text().strip() == 'complete' and
            (pilot / 'exit-state.tsv').read_text().split() == ['complete', '0'], 'capture/conversion incomplete')
    capture, conversion = read(pilot / 'capture-check.json'), read(pilot / 'conversion.json')
    require(capture['same_input_shape_coverage'] and conversion['native_pim_validation']['status'] == 'passed',
            'capture/producer validation failed')
    trace = pilot / 'mixed-v12.jsonl.gz'
    require(str(trace) == conversion['trace'], 'unexpected conversion output')
    # Verify the completed producer's compressed-byte digest before opening it.
    digests = dict((line.split(maxsplit=1)[1].strip(), line.split()[0])
                   for line in (pilot / 'trace.sha256').read_text().splitlines())
    actual_digest = digest(trace)
    require(digests.get(str(trace)) == actual_digest, 'completed trace digest mismatch')
    with gzip.open(trace, 'rt') as stream:
        header = json.loads(next(stream))
    require(header['schema'] == 'pim-mixed-trace-v12' and header['pim_capture'] == 'native-instruction' and
            header['native_pim_validation'] == conversion['native_pim_validation'] and
            header['cpu_reference_instructions_suppressed'] == 0 and header['omitted_pim_support'] == [],
            'native trace contract failed')
    cfg = copy.deepcopy(template)
    require(cfg['translation_prefetch']['policy'] == 'none' and not cfg['pim']['ideal_translation'] and
            not cfg['pim']['perfect_l1'], 'baseline must use real translations without prefetch')
    require(cfg['pim']['memory_ordering'] == 'address_disambiguated_ideal_coherence', 'wrong memory ordering')
    require(cfg['memory_hierarchy']['enabled'] and cfg['memory_hierarchy']['pte_shared'], 'shared PTE hierarchy required')
    cfg['schema'] = 'pim-stage513-native-pilot-v1'
    cfg['scope'] = 'complete 1+1 DeepSeek native pilot; not a steady-state or numeric-certified baseline'
    cfg['simulation'] = dict(summary_only=True, max_cycles=10_000_000_000)
    cfg['translation_prefetch']['suppress_known_pim_pages'] = True
    amx = {'LDTILECFG', 'STTILECFG', 'TILERELEASE', 'TILEZERO', 'TILELOADD', 'TILELOADDT1', 'TILESTORED', 'TDPBF16PS'}
    for op in amx & header['cpu_opcode_counts'].keys():
        timing = cfg['amx_timing'].get(op, {})
        require(timing.get('latency', 0) > 0 and timing.get('initiation_interval', 0) > 0 and timing.get('unit'),
                'actual AMX opcode lacks explicit timing: ' + op)
    return trace, conversion, cfg, actual_digest


def child_limits():
    import resource  # Linux server only; preflight helpers remain locally testable.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (16 * 1024**3, 16 * 1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024**3, 1024**3))


def main(args):
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    phase = 'preflight'
    try:
        require(args.cpu in os.sched_getaffinity(0), 'CPU not permitted')
        require(shutil.disk_usage(out).free > 30 * 1024**3, 'need >30 GiB disk headroom')
        trace, conversion, cfg, trace_hash = prepare(args.pilot.resolve(), read(args.config))
        numeric = read(args.numeric)
        require(numeric['status'] == 'completed' and numeric['same_capture_inputs'], 'numeric diagnostic incomplete/invalid')
        manifest = dict(schema='stage513-pilot-replay-plan-v1', trace=str(trace), trace_sha256=trace_hash,
                        binary=str(args.binary.resolve()), binary_sha256=digest(args.binary),
                        mmu=str(args.mmu.resolve()), mmu_sha256=digest(args.mmu),
                        numeric_result=str(args.numeric.resolve()), numeric_result_sha256=digest(args.numeric),
                        strict_numeric_passed=numeric['passed'], formal_steady_state_claim=False,
                        cpu=args.cpu, memory_limit_gib=16, each_case_timeout_seconds=args.timeout,
                        scope='same fixed-input native trace diagnostic only; no recapture or numerical certification',
                        translation_oracle_scope='all CPU and PIM translations; shared address-submission ports retained',
                        conversion=conversion, cases=['none', 'ideal_translation'])
        write(out / 'manifest.json', manifest)
        baseline = None
        for case in manifest['cases']:
            phase = case
            folder = out / case
            folder.mkdir()
            config = copy.deepcopy(cfg)
            config['pim']['ideal_translation'] = case == 'ideal_translation'
            write(folder / 'config.json', config)
            write(out / 'state.json', dict(status='running', phase=phase, started_at=time.strftime('%Y-%m-%dT%H:%M:%S%z')))
            start = time.monotonic()
            command = ['/usr/bin/time', '-v', '-o', str(folder / 'resources.txt'),
                       'timeout', '--signal=TERM', '--kill-after=30s', str(args.timeout) + 's',
                       'taskset', '-c', str(args.cpu), str(args.binary.resolve()), str(folder / 'config.json'),
                       str(args.mmu.resolve()), str(trace), str(folder / 'replay.json')]
            with (folder / 'replay.log').open('x') as log:
                process = subprocess.Popen(command, stdout=log, stderr=log, preexec_fn=child_limits)
                write(folder / 'process.json', dict(pid=process.pid, command=command))
                rc = process.wait()
            require(rc == 0, f'{case} failed with exit {rc}; partial output is not accepted')
            summary = read(folder / 'replay.json')['summary']
            require(summary['instructions'] == summary['retired'] == conversion['total_instructions'], 'instruction loss')
            require(summary['decode_windows'] == conversion['decode_windows'], 'decode-window mismatch')
            require(summary['measurement']['warmup_instructions'] == conversion['measurement_begin_event_seq'], 'wrong warmup')
            require(summary['measurement']['instructions'] == conversion['total_instructions'] -
                    conversion['measurement_begin_event_seq'], 'wrong measured length')
            require(summary['memory_ordering'] == config['pim']['memory_ordering'], 'ordering mismatch')
            if baseline is None:
                baseline = summary
            checked = validate(summary, baseline, config)
            checked['wall_seconds'] = time.monotonic() - start
            write(folder / 'validation.json', checked)
        write(out / 'state.json', dict(status='completed', phase='complete', strict_numeric_passed=numeric['passed'],
                                      formal_steady_state_claim=False))
    except Exception as error:
        write(out / 'state.json', dict(status='failed', phase=phase, error=str(error)))
        raise


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for field in ('pilot', 'config', 'mmu', 'binary', 'numeric', 'output'):
        p.add_argument('--' + field, type=Path, required=True)
    p.add_argument('--cpu', type=int, required=True)
    p.add_argument('--timeout', type=int, default=8 * 3600)
    a = p.parse_args()
    require(a.timeout > 0, 'positive timeout required')
    main(a)
