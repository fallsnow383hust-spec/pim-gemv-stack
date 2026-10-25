#!/usr/bin/env python3
"""Bounded, same-input native-PIM/CPU-GEMV numeric smoke; AMX GEMM in both."""
import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import sys

ATOL = 0.02
RTOL = 0.002
SCOPE = "1 warm-up + 1 measured decode token, 3 logit rows; integration smoke only, not model-quality certification or trace/replay performance"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def write_json(path, data):
    with Path(path).open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, allow_nan=False)
        output.write("\n")


def prepare(args):
    require(args.timeout > 0, "timeout must be positive")
    paths = {name: Path(getattr(args, name)).resolve() for name in ("driver", "pintool", "model", "prompt")}
    write_json(args.output / "run-plan.json", {
        "schema": "stage512-llm-numeric-plan-v1", "scope": SCOPE,
        "warmup_decode_tokens": 1, "measured_decode_tokens": 1,
        "native_pim_functional_only": True, "full_cpu_trace_collected": False,
        "acceptance": "all logits satisfy abs(actual-reference)<=atol+rtol*abs(reference), AND identical greedy argmax in all rows",
        "atol": ATOL, "rtol": RTOL, "cosine_is_diagnostic_not_a_replacement_for_the_gate": True,
        "roles": {"cpu_reference": "CPU GEMV plus the same AMX BF16 GEMM",
                  "native_pim": "actual PIM CPU loop with DBI functional emulation plus the same AMX BF16 GEMM"},
        "paths": {name: str(path) for name, path in paths.items()},
        "sha256": {name: digest(path) for name, path in paths.items()},
        "comparator_sha256": digest(__file__),
        "per_run_timeout_seconds": args.timeout,
    })


def load_case(path, native):
    workload = json.loads((path / "workload.json").read_text())
    routing = json.loads((path / "routing.json").read_text())
    require(workload.get("passed") and not workload.get("traced"), "requires a successful non-timing-trace diagnostic run")
    require(not workload.get("reference_gemm"), "both arms must use the same AMX GEMM, not scalar GEMM")
    require(workload.get("warmup_decode_tokens") == 1 and workload.get("measured_decode_tokens") == 1 and
            workload.get("completed_decode_tokens") == 2 and workload.get("logits_rows") == 3,
            "smoke must remain exactly 1 warm-up plus 1 measured decode token")
    require(not workload.get("eos_early"), "early EOS is not a completed smoke")
    require(workload.get("mode") == ("explicit_teacher_forcing" if native else "greedy_autoregressive"),
            "reference must choose the inputs; native must consume those same teacher-forced IDs")
    require(routing.get("schema") == "stage512-routing-v1", "requires the truthful Stage5.12 route writer")
    require(routing.get("native_pim_loop_enabled") is native, "wrong GEMV route role")
    require(routing.get("native_pim_coverage_ok") and not routing.get("overflow"), "route coverage failed")
    rows = routing["records"]
    require(all(r["status"] == 0 for r in rows), "route contains an error")
    require(not any(r["route"] in ("amx_error", "reference_bf16_gemm") or
                    (r["route"] == "cpu_fallback" and r["weight_type"] == "bf16") for r in rows),
            "AMX failure, scalar GEMM, or BF16 fallback invalidates this comparison")
    amx_calls = sum(r["calls"] for r in rows if r["route"] == "amx_bf16_gemm")
    pim_calls = sum(r["calls"] for r in rows if r["route"] == "pim_bf16_gemv")
    require(amx_calls > 0 and pim_calls > 0, "missing AMX/PIM candidate route coverage")
    expected_markers = sum(r["calls"] * ((r["reduction"] + 31) // 32) * ((r["outputs"] + 31) // 32)
                           for r in rows if r["route"] == "pim_bf16_gemv")
    require(routing["native_pim_completed_calls"] == (pim_calls if native else 0), "native call count disagrees with routing")
    require(routing["native_pim_emulated_markers"] == (expected_markers if native else 0), "native marker count disagrees with dimensions")
    values = array.array("f")
    require(values.itemsize == 4, "requires native four-byte IEEE float artifacts")
    values.frombytes((path / "logits.f32").read_bytes())
    require(len(values) == workload["logits_rows"] * workload["vocab_size"], "logit size mismatch")
    require(all(math.isfinite(v) for v in values), "nonfinite model logits")
    return workload, routing, values


def teacher(args):
    workload, _, _ = load_case(args.output / "cpu-reference", False)
    ids = workload["decode_input_token_ids"]
    require(len(ids) == 2 and all(isinstance(v, int) and 0 <= v < workload["vocab_size"] for v in ids),
            "invalid reference decode input IDs")
    with (args.output / "teacher.ids").open("x", encoding="ascii") as out:
        out.write(" ".join(map(str, ids)) + "\n")
    write_json(args.output / "teacher-inputs.json", {"source": "cpu-reference/workload.json",
        "decode_input_token_ids": ids, "reference_workload_sha256": digest(args.output / "cpu-reference/workload.json")})


def compare_rows(actual, expected, width, atol, rtol):
    require(width > 0 and len(actual) == len(expected) and len(actual) % width == 0,
            "comparison dimensions differ")
    result = []
    for row in range(len(actual) // width):
        a, b = actual[row * width:(row + 1) * width], expected[row * width:(row + 1) * width]
        errors = [abs(x - y) for x, y in zip(a, b)]
        scale = [atol + rtol * abs(y) for y in b]
        aa, bb = sum(x * x for x in a), sum(y * y for y in b)
        mse = sum(e * e for e in errors) / width
        top_a = sorted(range(width), key=a.__getitem__, reverse=True)
        top_b = sorted(range(width), key=b.__getitem__, reverse=True)
        result.append({"row": row, "phase": "prefill" if row == 0 else "warmup_decode" if row == 1 else "measured_decode",
            "max_abs_error": max(errors), "mean_abs_error": sum(errors) / width, "rmse": math.sqrt(mse),
            "outside_tolerance": sum(e > s for e, s in zip(errors, scale)),
            "max_tolerance_ratio": max(e / s for e, s in zip(errors, scale)),
            "cosine_similarity": sum(x * y for x, y in zip(a, b)) / math.sqrt(aa * bb) if aa and bb else None,
            "native_argmax": top_a[0], "reference_argmax": top_b[0], "argmax_equal": top_a[0] == top_b[0],
            "top10_overlap": len(set(top_a[:10]) & set(top_b[:10])),
            "native_top10": top_a[:10], "reference_top10": top_b[:10]})
    return result


def compare(args):
    plan = json.loads((args.output / "run-plan.json").read_text())
    require(plan["atol"] == ATOL and plan["rtol"] == RTOL, "acceptance thresholds changed after plan creation")
    ref_path, native_path = args.output / "cpu-reference", args.output / "native-pim"
    ref, ref_routes, expected = load_case(ref_path, False)
    native, native_routes, actual = load_case(native_path, True)
    for field in ("prompt_token_ids", "decode_input_token_ids", "vocab_size", "logits_rows", "warmup_decode_tokens",
                  "measured_decode_tokens", "context_capacity", "threads", "pim_accumulator_pairs", "pim_matrix_layout"):
        require(native[field] == ref[field], "different inputs/configuration: " + field)
    require([int(s) for s in (args.output / "teacher.ids").read_text().split()] == ref["decode_input_token_ids"],
            "teacher file differs from reference input IDs")
    fields = ("route", "phase", "weight_type", "input_type", "reduction", "outputs", "tokens", "batches", "calls", "macs")
    signatures = lambda route: sorted(tuple(row[key] for key in fields) for row in route["records"])
    require(signatures(native_routes) == signatures(ref_routes), "AMX/fallback/GEMV operator shapes or counts differ")
    for name in ("functional-only.trace.jsonl", "functional-only.markers.jsonl"):
        path = native_path / name
        require(not path.exists() or path.stat().st_size == 0,
                "functional-only mode unexpectedly emitted a timing trace: " + name)
    rows = compare_rows(actual, expected, ref["vocab_size"], ATOL, RTOL)
    require([r["native_argmax"] for r in rows] == native["greedy_prediction_token_ids"], "native saved argmax disagrees with logits")
    require([r["reference_argmax"] for r in rows] == ref["greedy_prediction_token_ids"], "reference saved argmax disagrees with logits")
    passed = all(r["outside_tolerance"] == 0 and r["argmax_equal"] for r in rows)
    result = {"schema": "stage512-llm-numeric-smoke-v1", "status": "completed", "passed": passed,
        "scope": SCOPE, "acceptance": plan["acceptance"], "atol": ATOL, "rtol": RTOL,
        "float_format": "native-endian float32", "byteorder": sys.byteorder,
        "same_decode_inputs": True, "same_amx_gemm": True, "same_operator_shapes_and_counts": True,
        "full_cpu_trace_collected": False, "simulator_replay_performed": False,
        "host_run_time_is_not_comparable_performance": True,
        "prompt_tokens": ref["prompt_tokens"], "compared_logits": len(actual),
        "native_pim_completed_calls": native_routes["native_pim_completed_calls"],
        "native_pim_emulated_markers": native_routes["native_pim_emulated_markers"],
        "all_rows_top1_equal": all(r["argmax_equal"] for r in rows),
        "total_outside_tolerance": sum(r["outside_tolerance"] for r in rows),
        "max_abs_error": max(r["max_abs_error"] for r in rows), "rows": rows,
        "sha256": {name: {filename: digest(path / filename) for filename in ("workload.json", "routing.json", "logits.f32")}
                   for name, path in (("cpu_reference", ref_path), ("native_pim", native_path))}}
    write_json(args.output / "results.json", result)
    print(json.dumps({key: result[key] for key in ("status", "passed", "max_abs_error", "total_outside_tolerance", "all_rows_top1_equal")}, indent=2))
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("output", type=Path)
    for name in ("driver", "pintool", "model", "prompt"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--timeout", type=int, default=1800)
    for command in ("teacher", "compare"):
        sub.add_parser(command).add_argument("output", type=Path)
    p = sub.add_parser("failed")
    p.add_argument("output", type=Path)
    p.add_argument("--phase", required=True)
    p.add_argument("--exit-code", type=int, required=True)
    args = parser.parse_args()
    if args.command == "prepare": prepare(args)
    elif args.command == "teacher": teacher(args)
    elif args.command == "compare": return compare(args)
    elif not (args.output / "results.json").exists():
        write_json(args.output / "results.json", {"schema": "stage512-llm-numeric-smoke-v1", "status": "failed",
            "passed": False, "scope": SCOPE, "failed_phase": args.phase, "exit_code": args.exit_code,
            "full_cpu_trace_collected": False, "simulator_replay_performed": False,
            "note": "No numerical acceptance is inferred from an incomplete run; see phase stderr and run-plan.json."})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
