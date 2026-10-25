#!/usr/bin/env python3
"""Check bounded same-input GEMV diagnostics without redefining model acceptance."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re

if __package__:
    from .check_stage512_llm_numeric import digest, load_case, require, write_json
else:
    from check_stage512_llm_numeric import digest, load_case, require, write_json

SCHEMA = "stage512-gemv-diagnostic-summary-v1"
SCOPE = "1 warm-up + 1 measured decode token; same-actual-input local GEMV diagnosis only; not timing or model-quality acceptance"


def prepare(args):
    require(args.timeout > 0, "timeout must be positive")
    prior = args.prior_smoke.resolve()
    workload, _, _ = load_case(prior / "native-pim", True)
    original_plan = json.loads((prior / "run-plan.json").read_text())
    original_result = json.loads((prior / "results.json").read_text())
    require(original_result.get("schema") == "stage512-llm-numeric-smoke-v1" and
            original_result.get("status") == "completed", "requires a completed original numeric smoke, including a failed numerical gate")
    paths = {name: Path(getattr(args, name)).resolve() for name in ("driver", "pintool", "model", "prompt")}
    hashes = {name: digest(path) for name, path in paths.items()}
    for key in ("model", "prompt"):
        require(hashes[key] == original_plan["sha256"][key], "changed original smoke input: " + key)
    ids = [int(v) for v in (prior / "teacher.ids").read_text().split()]
    require(ids == workload["decode_input_token_ids"], "prior teacher IDs do not match its native run")
    with (args.output / "teacher.ids").open("x", encoding="ascii") as out:
        out.write(" ".join(map(str, ids)) + "\n")
    write_json(args.output / "run-plan.json", {
        "schema": "stage512-gemv-diagnostic-plan-v1", "scope": SCOPE,
        "prior_smoke": str(prior), "paths": {k: str(v) for k, v in paths.items()}, "sha256": hashes,
        "prior_artifact_sha256": {name: digest(prior / name) for name in
            ("run-plan.json", "results.json", "teacher.ids", "native-pim/workload.json", "native-pim/routing.json", "native-pim/logits.f32")},
        "comparator_sha256": digest(__file__), "per_run_timeout_seconds": args.timeout,
        "warmup_decode_tokens": 1, "measured_decode_tokens": 1,
        "diagnostic_atol": 1e-5, "diagnostic_rtol": 1e-5,
        "original_model_gate_passed": original_result["passed"],
        "original_model_atol": original_result["atol"], "original_model_rtol": original_result["rtol"],
        "full_cpu_trace_collected": False, "simulator_replay_performed": False,
        "requirements": "unchanged native logits, complete same-shape native GEMV coverage and exact independent scalar-tile agreement; ggml tolerance is diagnostic only",
    })


def finite_numbers(value):
    if isinstance(value, float):
        require(math.isfinite(value), "nonfinite number in diagnostic artifact")
    elif isinstance(value, dict):
        for item in value.values(): finite_numbers(item)
    elif isinstance(value, list):
        for item in value: finite_numbers(item)


def read_diagnostic(path, routing):
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    finite_numbers(records)
    require(len(records) >= 3 and records[0].get("event") == "metadata" and
            records[-1].get("event") == "summary", "diagnostic metadata/final summary missing")
    metadata, summary, rows = records[0], records[-1], records[1:-1]
    require(metadata.get("schema") == "stage512-same-input-gemv-diagnostic-v1", "unexpected diagnostic schema")
    require(metadata.get("diagnostic_atol") == 1e-5 and metadata.get("diagnostic_rtol") == 1e-5,
            "local diagnostic labels changed")
    require(all(row.get("output_not_modified") is True for row in records), "diagnostic lacks read-only output contract")
    require(all(row.get("event") == "gemv" and row.get("call_index") == index for index, row in enumerate(rows, 1)),
            "unexpected event or discontinuous GEMV call sequence")
    require(len({row["invocation_id"] for row in rows}) == len(rows), "duplicate GEMV invocation")
    expected_shapes = Counter()
    for row in routing["records"]:
        if row["route"] == "pim_bf16_gemv":
            expected_shapes[(row["reduction"], row["outputs"])] += row["calls"]
    require(Counter((row["m"], row["k"]) for row in rows) == expected_shapes,
            "diagnostic shapes/call counts disagree with native routing")
    for row in rows:
        require(row["m"] > 0 and row["k"] > 0 and row["ldm"] >= row["m"], "invalid GEMV dimensions")
        require(row["matrix_type"] == "bf16" and row["output_type"] == "f32" and row["actual_vector_type"] == "bf16",
                "unexpected actual GEMV element types")
        require(row["matrix_nb0"] == 2 and row["matrix_nb1"] == row["ldm"] * 2 and row["output_nb0"] == 4 and
                (row["original_input_type"] != "bf16" or row["original_input_nb0"] == 2), "unsupported element stride")
        require(row["actual_vector_bytes"] == row["m"] * 2 and
                re.fullmatch(r"[0-9a-f]{16}", row["input_bf16_fnv1a64"]), "missing actual-input fingerprint/size")
        for key in ("bitwise_different_outputs", "outside_diagnostic_tolerance", "native_vs_scalar_tile_bitwise_mismatches"):
            require(isinstance(row[key], int) and 0 <= row[key] <= row["k"], "invalid mismatch count: " + key)
        for key, expected in (("matrix_logical_bytes", row["m"] * row["k"] * 2),
                              ("matrix_span_bytes", ((row["k"] - 1) * row["ldm"] + row["m"]) * 2),
                              ("output_bytes", row["k"] * 4)):
            require(key not in row or row[key] == expected, "invalid byte extent: " + key)
    totals = {"calls": len(rows), "outputs_compared": sum(row["k"] for row in rows),
              "outside_diagnostic_tolerance": sum(row["outside_diagnostic_tolerance"] for row in rows),
              "native_vs_scalar_tile_bitwise_mismatches": sum(row["native_vs_scalar_tile_bitwise_mismatches"] for row in rows),
              "max_abs_native_vs_ggml": max(row["max_abs_error"] for row in rows)}
    require(all(summary.get(k) == v for k, v in totals.items()), "summary disagrees with per-GEMV records")
    require(totals["calls"] == routing["native_pim_completed_calls"], "incomplete diagnostic native coverage")
    first = next((row for row in rows if row["bitwise_different_outputs"]), None)
    worst = max(rows, key=lambda row: row["max_abs_error"])
    for name, row in (("first_bitwise_difference", first), ("worst", worst)):
        require(summary[name + "_invocation"] == (row["invocation_id"] if row else 0) and
                summary[name + "_tensor"] == (row["tensor"] if row else ""), "summary misidentifies " + name)
    return metadata, summary, rows, first, worst


def summarize(args):
    plan = json.loads((args.output / "run-plan.json").read_text())
    prior = Path(plan["prior_smoke"])
    for name, expected in plan["prior_artifact_sha256"].items():
        require(digest(prior / name) == expected, "original smoke artifact changed: " + name)
    baseline, base_route, _ = load_case(prior / "native-pim", True)
    current, route, _ = load_case(args.output / "native-pim", True)
    for key in ("prompt_token_ids", "decode_input_token_ids", "vocab_size", "logits_rows", "context_capacity", "threads",
                "pim_accumulator_pairs", "pim_matrix_layout"):
        require(current[key] == baseline[key], "diagnostic inputs/config changed: " + key)
    require([int(s) for s in (args.output / "teacher.ids").read_text().split()] == baseline["decode_input_token_ids"],
            "diagnostic teacher file changed")
    fields = ("route", "phase", "weight_type", "input_type", "reduction", "outputs", "tokens", "batches", "calls", "macs")
    signature = lambda value: sorted(tuple(row[key] for key in fields) for row in value["records"])
    require(signature(route) == signature(base_route), "diagnostic operator routes/counts changed")
    for filename in ("functional-only.trace.jsonl", "functional-only.markers.jsonl"):
        path = args.output / "native-pim" / filename
        require(not path.exists() or path.stat().st_size == 0, "unexpected timing trace: " + filename)
    require(digest(args.output / "native-pim/logits.f32") == digest(prior / "native-pim/logits.f32"),
            "diagnostic changed native model logits; cannot claim observational equivalence")
    metadata, summary, rows, first, worst = read_diagnostic(args.output / "gemv-diagnostic.jsonl", route)
    exact = summary["native_vs_scalar_tile_bitwise_mismatches"] == 0
    result = {"schema": SCHEMA, "status": "completed", "diagnostic_valid": True, "scope": SCOPE,
        "native_matches_independent_scalar_tile_bitwise": exact,
        "all_gemv_outputs_within_local_diagnostic_tolerance": summary["outside_diagnostic_tolerance"] == 0,
        "same_inputs_and_operator_routes": True, "native_model_logits_unchanged_sha256": True,
        "original_model_gate_passed": plan["original_model_gate_passed"],
        "original_model_atol": plan["original_model_atol"], "original_model_rtol": plan["original_model_rtol"],
        "original_model_gate_reclassified": False, "full_cpu_trace_collected": False,
        "simulator_replay_performed": False, "host_run_time_is_not_performance": True,
        "metadata": metadata, "summary": summary, "first_bitwise_difference": first, "worst_gemv": worst,
        "mxcsr_values": sorted({row["mxcsr"] for row in rows}),
        "sha256": {"diagnostic": digest(args.output / "gemv-diagnostic.jsonl"),
                   "native_logits": digest(args.output / "native-pim/logits.f32")}}
    write_json(args.output / "results.json", result)
    print(json.dumps({"diagnostic_valid": True, "native_matches_scalar_tile_bitwise": exact,
        "original_model_gate_passed": plan["original_model_gate_passed"], "summary": summary}, indent=2))
    return 0 if exact else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("output", type=Path)
    prep.add_argument("--prior-smoke", type=Path, required=True)
    for key in ("driver", "pintool", "model", "prompt"): prep.add_argument("--" + key, required=True)
    prep.add_argument("--timeout", type=int, default=1800)
    sub.add_parser("summarize").add_argument("output", type=Path)
    fail = sub.add_parser("failed")
    fail.add_argument("output", type=Path)
    fail.add_argument("--phase", required=True)
    fail.add_argument("--exit-code", type=int, required=True)
    args = parser.parse_args()
    if args.command == "prepare": prepare(args)
    elif args.command == "summarize": return summarize(args)
    elif not (args.output / "results.json").exists():
        write_json(args.output / "results.json", {"schema": SCHEMA, "status": "failed", "diagnostic_valid": False,
            "scope": SCOPE, "failed_phase": args.phase, "exit_code": args.exit_code,
            "original_model_gate_reclassified": False, "full_cpu_trace_collected": False,
            "simulator_replay_performed": False})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
