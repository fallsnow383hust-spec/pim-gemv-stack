#!/usr/bin/env python3
"""Exercise six replay/reporting paths on a SMALL native probe, not an LLM run."""
import argparse
import copy
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.run_stage513_prefetch import profiles, metrics
from scripts.run_stage511_suite import validate, effects
from scripts.run_stage513_replay import child_limits, digest, read, require, write


def main(args):
    require(args.cpu in os.sched_getaffinity(0), 'CPU not permitted')
    require(args.trace.stat().st_size < 16 * 1024**2, 'integration test accepts only a small plain JSONL probe')
    with args.trace.open() as stream:
        header = json.loads(next(stream))
        instructions = sum(json.loads(line)['event'] in ('CPU_INSTR', 'PIM_OP') for line in stream)
    require(header['schema'] == 'pim-mixed-trace-v12' and
            header['native_pim_validation']['status'] == 'passed', 'validated native probe required')
    require(0 < instructions < 10000, 'probe instruction count out of scope')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    base = read(args.config)
    configs = {'none': base, 'ideal_translation': copy.deepcopy(base), **profiles(base)}
    configs['ideal_translation']['pim']['ideal_translation'] = True
    result = dict(schema='stage513-prefetch-integration-test-v1', status='running',
                  scope='small native probe only; NOT DeepSeek performance or prefetch effectiveness',
                  instructions=instructions, cases={},
                  inputs={key: dict(path=str(path.resolve()), sha256=digest(path))
                          for key, path in [('binary', args.binary), ('trace', args.trace),
                                            ('mmu', args.mmu), ('config', args.config)]})
    baseline = None
    write(out / 'integration-test.json', result)
    for name, cfg in configs.items():
        folder = out / name
        folder.mkdir()
        # The inherited config is unchanged, but its provenance label must not
        # misrepresent a tiny verification trace as the full DeepSeek stream.
        cfg = copy.deepcopy(cfg)
        cfg['scope'] = result['scope']
        write(folder / 'config.json', cfg)
        with (folder / 'replay.log').open('x') as log:
            completed = subprocess.run(['timeout', '--signal=TERM', '--kill-after=5s', '60s',
                'taskset', '-c', str(args.cpu), str(args.binary.resolve()), str(folder / 'config.json'),
                str(args.mmu.resolve()), str(args.trace.resolve()), str(folder / 'replay.json')],
                stdout=log, stderr=log, preexec_fn=child_limits)
        require(completed.returncode == 0, name + ' simulator failed')
        summary = read(folder / 'replay.json')['summary']
        require(summary['instructions'] == summary['retired'] == instructions, 'probe instruction loss')
        require(summary['decode_windows'] == header['decode_windows'], 'probe windows changed')
        require(summary['measurement']['warmup_instructions'] == header['measurement_begin_event_seq'],
                'probe warmup changed')
        baseline = summary if baseline is None else baseline
        validation = validate(summary, baseline, cfg)
        m = metrics(summary)
        require(m['measured_tokens'] == sum(w['phase'] == 'measured' for w in header['decode_windows']),
                'measured-token denominator mismatch')
        require(m['cycles_per_token'] == m['cycles'] / m['measured_tokens'], 'cycles/token mismatch')
        write(folder / 'validation.json', validation)
        write(folder / 'metrics.json', m)
        result['cases'][name] = dict(status='passed', measured_cycles=m['cycles'],
            measured_tokens=m['measured_tokens'], prefetch_rates=m['prefetch_rates'],
            effects_vs_none=effects(m, baseline['measurement']))
        write(out / 'integration-test.json', result)
    result['status'] = 'passed'
    write(out / 'integration-test.json', result)
    print(json.dumps(dict(status='passed', cases=len(configs), instructions=instructions,
                          scope=result['scope'])))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trace', 'config', 'mmu', 'binary', 'output'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--cpu', type=int, required=True)
    main(p.parse_args())
