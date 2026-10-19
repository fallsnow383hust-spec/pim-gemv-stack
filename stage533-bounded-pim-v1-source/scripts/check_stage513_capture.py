#!/usr/bin/env python3
"""Capture/coverage acceptance, deliberately distinct from model numeric gates."""
import argparse
from collections import Counter
import json
from pathlib import Path


def check(root):
    root = Path(root)
    work = json.loads((root / 'workload.json').read_text())
    reference = json.loads((root / 'reference/workload.json').read_text())
    routing = json.loads((root / 'reference/routing.json').read_text())
    records = [json.loads(s) for s in (root / 'markers.jsonl').read_text().splitlines()]
    meta, summary = records[0], records[-1]
    assert work['passed'] and work['traced'] and work['mode'] == 'explicit_teacher_forcing'
    assert work['kv_cache_type'] == 'f32'
    assert reference['passed'] and reference['kv_cache_type'] == 'f32'
    for field in ('prompt_token_ids', 'decode_input_token_ids', 'warmup_decode_tokens', 'measured_decode_tokens'):
        assert work[field] == reference[field], field
    assert meta['native_boundary_observer'] is True
    assert summary['event'] == 'TRACE_SUMMARY' and summary['roi_closed']
    for name in ('collector_failed', 'observer_boundary_open', 'single_thread_violations',
                 'core_migrations', 'application_exit_code', 'suppressed_reference_instructions'):
        assert summary[name] == 0, (name, summary[name])
    count = work['warmup_decode_tokens'] + work['measured_decode_tokens']
    assert work['completed_decode_tokens'] == count == summary['decode_windows']
    for event in ('DECODE_BEGIN', 'DECODE_END'):
        assert [r['decode_index'] for r in records if r['event'] == event] == list(range(count))
    assert [r['decode_index'] for r in records if r['event'] == 'MEASURE_BEGIN'] == [work['warmup_decode_tokens']]
    starts = [r for r in records if r['event'] == 'PIM_GEMV_BEGIN']
    ends = [r for r in records if r['event'] == 'PIM_GEMV_END']
    assert [r['invocation_id'] for r in starts] == [r['invocation_id'] for r in ends]
    assert len(starts) == summary['observer_roi_gemv_calls'] > 0
    assert summary['observer_amx_calls'] > 0  # Includes real prefill, outside trace.
    expected_shapes, actual_shapes = Counter(), Counter()
    for r in routing['records']:
        if r['route'] == 'pim_bf16_gemv' and r['phase'] in ('warmup_decode', 'measured_decode'):
            assert r['tokens'] == 1 and r['batches'] == 1
            expected_shapes[(r['phase'], r['reduction'], r['outputs'])] += r['calls']
    phase = None
    for r in records:
        if r['event'] == 'DECODE_BEGIN':
            phase = 'warmup_decode' if r['decode_index'] < work['warmup_decode_tokens'] else 'measured_decode'
        elif r['event'] == 'PIM_GEMV_BEGIN':
            actual_shapes[(phase, r['m'], r['k'])] += 1
    assert expected_shapes and expected_shapes == actual_shapes, 'reference/native GEMV shape coverage mismatch'
    assert summary['observer_amx_calls'] == sum(r['calls'] for r in routing['records']
                                               if r['route'] == 'amx_bf16_gemm'), 'AMX route count mismatch'
    expected = sum(((r['m'] + 31) // 32) * ((r['k'] + 31) // 32) for r in starts)
    assert expected == summary['pim_instructions']
    result = dict(status='capture_coverage_passed_not_model_numeric_certification',
                  decode_windows=count, pim_invocations=len(starts), pim_instructions=expected,
                  cpu_instructions=summary['cpu_instructions'],
                  same_input_shape_coverage=True,
                  observer_amx_calls_including_prefill=summary['observer_amx_calls'],
                  strict_model_numeric_gate='not_evaluated_for_this_capture',
                  formal_steady_state_claim=False,
                  trace_bytes=(root / 'native.jsonl.gz').stat().st_size)
    with (root / 'capture-check.json').open('x') as out:
        json.dump(result, out, indent=2)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root')
    print(json.dumps(check(parser.parse_args().root), indent=2))
