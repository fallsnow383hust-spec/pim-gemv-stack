#!/usr/bin/env python3
"""Same-input clean-native/CPU logits: strict existing gate, no timing claims."""
import argparse
import array
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_stage512_llm_numeric import ATOL, RTOL, compare_rows, digest, require


def compare(root, pilot):
    root, pilot = Path(root), Path(pilot)
    captured = json.loads((pilot / 'workload.json').read_text())
    cases, values = {}, {}
    for name in ('cpu-reference', 'native-pim'):
        folder = root / name
        w = json.loads((folder / 'workload.json').read_text())
        require(w['passed'] and not w['traced'] and not w['reference_gemm'] and not w['eos_early'],
                'invalid diagnostic workload')
        require(w['mode'] == 'explicit_teacher_forcing' and w['kv_cache_type'] == 'f32', 'fixed-input F32 KV required')
        for field in ('prompt_token_ids', 'decode_input_token_ids', 'context_capacity', 'vocab_size',
                      'threads', 'warmup_decode_tokens', 'measured_decode_tokens', 'completed_decode_tokens',
                      'pim_accumulator_pairs', 'pim_matrix_layout', 'kv_cache_type'):
            require(w[field] == captured[field], 'diagnostic/capture mismatch: ' + field)
        require(w['warmup_decode_tokens'] == w['measured_decode_tokens'] == 1 and w['logits_rows'] == 3,
                'bounded pilot diagnostic must have three logit rows')
        v = array.array('f')
        require(v.itemsize == 4, 'four-byte float required')
        v.frombytes((folder / 'logits.f32').read_bytes())
        require(len(v) == 3 * w['vocab_size'] and all(math.isfinite(x) for x in v), 'invalid/nonfinite logits')
        cases[name], values[name] = w, v
    routes = json.loads((root / 'cpu-reference/routing.json').read_text())
    require(routes['schema'] == 'stage512-routing-v1' and not routes['native_pim_loop_enabled'] and
            not routes['overflow'] and routes['native_pim_coverage_ok'], 'invalid CPU reference routes')
    rows = routes['records']
    require(all(r['status'] == 0 for r in rows), 'route failure')
    require(not any(r['route'] in ('amx_error', 'reference_bf16_gemm') or
                    (r['route'] == 'cpu_fallback' and r['weight_type'] == 'bf16') for r in rows),
            'BF16 fallback or non-AMX GEMM')
    signature = lambda rs: sorted((r['route'], r['phase'], r['reduction'], r['outputs'],
                                   r['tokens'], r['batches'], r['calls']) for r in rs)
    capture_routes = json.loads((pilot / 'reference/routing.json').read_text())
    require(signature(rows) == signature(capture_routes['records']), 'reference capture/diagnostic coverage mismatch')
    require(sum(r['calls'] for r in rows if r['route'] == 'amx_bf16_gemm') > 0, 'AMX coverage missing')
    expected = sum(r['calls'] * ((r['reduction'] + 31) // 32) * ((r['outputs'] + 31) // 32)
                   for r in rows if r['route'] == 'pim_bf16_gemv')
    native = cases['native-pim']
    require(native.get('numeric_diagnostic_only') is True and expected > 0 and
            native['native_pim_emulated_markers'] == expected, 'clean-native emulation count mismatch')
    note = json.loads((root / 'native-pim/routing.json').read_text())
    require(note['schema'] == 'stage513-numeric-routing' and note['performance_claim'] is False and
            native['native_timing_enabled'] is False, 'numeric run must not claim capture timing')
    require('functional-only: no trace' in (root / 'native-pim/stderr.log').read_text(), 'not functional-only Pin')
    for name in ('functional-only.trace.jsonl', 'functional-only.markers.jsonl'):
        p = root / 'native-pim' / name
        require(not p.exists() or p.stat().st_size == 0, 'numeric run emitted a timing trace')
    compared = compare_rows(values['native-pim'], values['cpu-reference'], native['vocab_size'], ATOL, RTOL)
    for key, field in (('native-pim', 'native_argmax'), ('cpu-reference', 'reference_argmax')):
        require([r[field] for r in compared] == cases[key]['greedy_prediction_token_ids'], 'saved argmax mismatch')
    return dict(schema='stage513-clean-native-numeric-v1', status='completed',
                passed=all(r['outside_tolerance'] == 0 and r['argmax_equal'] for r in compared),
                scope='same-input 1+1 pilot, same clean kernel libraries; not model-quality or performance certification',
                atol=ATOL, rtol=RTOL, thresholds_unchanged_from_stage512=True,
                same_capture_inputs=True, kv_cache_type='f32', full_cpu_trace_collected=False,
                expected_emulated_markers_including_prefill=expected,
                compared_logits=len(values['native-pim']), rows=compared,
                total_outside_tolerance=sum(r['outside_tolerance'] for r in compared),
                all_rows_top1_equal=all(r['argmax_equal'] for r in compared),
                max_abs_error=max(r['max_abs_error'] for r in compared),
                sha256={n: {f: digest(root / n / f) for f in ('logits.f32', 'workload.json', 'routing.json')}
                        for n in cases})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('output', type=Path)
    p.add_argument('pilot', type=Path)
    a = p.parse_args()
    try:
        result = compare(a.output, a.pilot)
    except (ValueError, KeyError, TypeError, OSError) as error:
        result = dict(schema='stage513-clean-native-numeric-v1', status='invalid', passed=False, error=str(error))
    with (a.output / 'results.json').open('x') as out:
        json.dump(result, out, indent=2, allow_nan=False)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)
