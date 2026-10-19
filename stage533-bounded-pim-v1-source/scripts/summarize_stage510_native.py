#!/usr/bin/env python3
"""Summarize separate execution, kernel, logit and trajectory checks."""
import argparse
import hashlib
import json
from pathlib import Path


def summarize(root):
    cases = ("smoke-amx", "full-amx", "full-reference", "teacher-amx", "teacher-reference", "diagnostic-amx")
    work = {case: json.loads((root / case / "workload.json").read_text()) for case in cases}
    numeric = json.loads((root / "logits-comparison.json").read_text())
    lines = (root / "diagnostic-amx" / "stderr.log").read_text().splitlines()
    diagnostics = [json.loads(line.split(" ", 1)[1]) for line in lines if line.startswith("STAGE510_AMX_DIAGNOSTIC ")]
    if len(diagnostics) != numeric["amx_gemm_calls"]:
        raise ValueError("missing same-input GEMM diagnostics")
    a, b = work["full-amx"], work["full-reference"]
    if a["prompt_token_ids"] != b["prompt_token_ids"] or a["mode"] != "greedy_autoregressive" or b["mode"] != a["mode"]:
        raise ValueError("full-run comparison is not same-prompt independent greedy generation")
    first = next(({"prediction_index": i, "amx_token": x, "reference_token": y}
                  for i, (x, y) in enumerate(zip(a["greedy_prediction_token_ids"], b["greedy_prediction_token_ids"])) if x != y), None)
    trajectory_equal = (a["decode_input_token_ids"] == b["decode_input_token_ids"] and
                        a["greedy_prediction_token_ids"] == b["greedy_prediction_token_ids"])
    routes = json.loads((root / "full-amx" / "routing.json").read_text())["records"]
    measured = {}
    for record in routes:
        if record["phase"] != "measured_decode":
            continue
        row = measured.setdefault(record["route"], {"calls": 0, "macs": 0, "native_us": 0})
        for key in row:
            row[key] += record[key]
    for row in measured.values():
        row["fraction_of_native_measured_region"] = row["native_us"] / a["measured_native_us"]
    paths = [root / c / f for c in cases for f in ("workload.json", "routing.json")]
    paths += [root / "logits-comparison.json", root / "diagnostic-amx" / "stderr.log"]
    return {"schema": "stage510-native-integration-v1",
            "status": "checks_complete" if numeric["passed"] and trajectory_equal else "compatibility_gate_failed",
            "formal_baseline_ready": False,
            "scope": "SmolLM2 software integration, not representative 7B performance or model-quality certification",
            "all_execution_windows_completed": all(w["passed"] for w in work.values()),
            "prompt_tokens": a["prompt_tokens"], "warmup": a["warmup_decode_tokens"],
            "measured": a["measured_decode_tokens"], "greedy_trajectory_equal": trajectory_equal,
            "first_greedy_mismatch": first, "first_mismatch_semantics": "prediction 0 follows prefill; prediction i>0 follows decode i-1",
            "same_input_logit_gate_passed": numeric["passed"], "logit_atol": numeric["atol"], "logit_rtol": numeric["rtol"],
            "compared_logits": numeric["compared_logits"],
            "maximum_logit_absolute_error": max(r["max_abs_error"] for r in numeric["rows"]),
            "gemm_diagnostics": {"calls": len(diagnostics), "checked_outputs": sum(d["output_count"] for d in diagnostics),
                "checked_conversions": sum(d["conversion_count"] for d in diagnostics),
                "conversion_bit_mismatches": sum(d["conversion_bit_mismatches"] for d in diagnostics),
                "nonfinite_count": sum(d["nonfinite_count"] for d in diagnostics),
                "max_pair_absolute_error": max(d["max_pair_abs"] for d in diagnostics),
                "max_operator_rmse": max(d["rmse"] for d in diagnostics),
                "first_operator": diagnostics[0], "worst_pair_operator": max(diagnostics, key=lambda d: d["max_pair_abs"])},
            "native_measured_region_us": a["measured_native_us"], "native_measured_routes": measured,
            "limitations": ["F16/F32 attention remains CPU fallback; all-GEMM-AMX is not implemented",
                "native route times include profiling overhead; these are not simulator cycles",
                "small same-input FP32 accumulation differences may propagate through BF16 rounding; full-model gate remains failed",
                "AMX kernel arithmetic and chosen replay latency are separate validation claims"],
            "artifact_sha256": {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    result = summarize(args.root)
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write("\n")
    print(json.dumps({key: result[key] for key in ("status", "all_execution_windows_completed", "greedy_trajectory_equal", "same_input_logit_gate_passed", "first_greedy_mismatch")}, indent=2))


if __name__ == "__main__":
    main()
