#!/usr/bin/env python3
"""Verify same-input AMX/reference model logits, not simulator performance."""
import argparse
import array
import hashlib
import json
import math
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_case(path):
    workload = json.loads((path / "workload.json").read_text())
    routing = json.loads((path / "routing.json").read_text())
    values = array.array("f")
    values.frombytes((path / "logits.f32").read_bytes())
    if values.itemsize != 4:
        raise ValueError("requires native float32 artifacts")
    if len(values) != workload["logits_rows"] * workload["vocab_size"]:
        raise ValueError("logit shape mismatch")
    if not all(math.isfinite(x) for x in values):
        raise ValueError("nonfinite logits")
    if not workload["passed"] or workload["traced"] or workload["mode"] != "explicit_teacher_forcing":
        raise ValueError("requires successful explicit native teacher-forcing runs")
    if routing["overflow"] or any(r["status"] for r in routing["records"]):
        raise ValueError("invalid routing records")
    if any(r["route"] == "cpu_fallback" and r["weight_type"] == "bf16" for r in routing["records"]):
        raise ValueError("BF16 fell back")
    return workload, routing, values


def compare(amx_path, reference_path, atol=0.02, rtol=0.002):
    amx, amx_routes, actual = load_case(amx_path)
    ref, ref_routes, expected = load_case(reference_path)
    for field in ("prompt_token_ids", "decode_input_token_ids", "vocab_size", "logits_rows",
                  "warmup_decode_tokens", "measured_decode_tokens", "context_capacity"):
        if amx[field] != ref[field]:
            raise ValueError(f"different input/configuration: {field}")
    if amx["reference_gemm"] or not ref["reference_gemm"]:
        raise ValueError("AMX/reference roles are reversed or missing")
    amx_calls = sum(r["calls"] for r in amx_routes["records"] if r["route"] == "amx_bf16_gemm")
    ref_calls = sum(r["calls"] for r in ref_routes["records"] if r["route"] == "reference_bf16_gemm")
    if not amx_calls or amx_calls != ref_calls:
        raise ValueError("different eligible GEMM call counts")
    rows = []
    width = amx["vocab_size"]
    for i in range(amx["logits_rows"]):
        a, b = actual[i * width:(i + 1) * width], expected[i * width:(i + 1) * width]
        error = [abs(x - y) for x, y in zip(a, b)]
        scale = [atol + rtol * abs(y) for y in b]
        top_a, top_b = max(range(width), key=a.__getitem__), max(range(width), key=b.__getitem__)
        square_a, square_b = sum(x * x for x in a), sum(y * y for y in b)
        mse_sum = sum(x * x for x in error)
        max_a, max_b = max(a), max(b)
        norm_a, norm_b = sum(math.exp(x - max_a) for x in a), sum(math.exp(y - max_b) for y in b)
        log_z_a, log_z_b = max_a + math.log(norm_a), max_b + math.log(norm_b)
        kl = sum(math.exp(y - log_z_b) * ((y - log_z_b) - (x - log_z_a)) for x, y in zip(a, b))
        top10_a = sorted(range(width), key=a.__getitem__, reverse=True)[:10]
        top10_b = sorted(range(width), key=b.__getitem__, reverse=True)[:10]
        rows.append({"row": i, "phase": "prefill" if i == 0 else "decode",
                     "max_abs_error": max(error), "mean_abs_error": sum(error) / width,
                     "rmse": math.sqrt(mse_sum / width),
                     "nrmse_reference_rms": math.sqrt(mse_sum / square_b) if square_b else None,
                     "cosine_similarity": sum(x * y for x, y in zip(a, b)) / math.sqrt(square_a * square_b)
                        if square_a and square_b else None,
                     "kl_reference_to_amx_nats": kl,
                     "top10_overlap": len(set(top10_a) & set(top10_b)),
                     "amx_top10": top10_a, "reference_top10": top10_b,
                     "max_tolerance_ratio": None if any(e and not s for e, s in zip(error, scale)) else
                        max(e / s if s else 0 for e, s in zip(error, scale)),
                     "outside_tolerance": sum(e > s for e, s in zip(error, scale)),
                     "amx_argmax": top_a, "reference_argmax": top_b,
                     "argmax_equal": top_a == top_b})
    passed = all(r["outside_tolerance"] == 0 and r["argmax_equal"] for r in rows)
    return {"schema": "stage510-native-logits-comparison-v1", "passed": passed,
            "acceptance": "all logits within atol+rtol*abs(reference), plus identical greedy argmax",
            "atol": atol, "rtol": rtol, "float_format": "native-endian float32",
            "scope": "three-token integration test, not model-quality certification",
            "prompt_tokens": amx["prompt_tokens"], "compared_logits": len(actual),
            "amx_gemm_calls": amx_calls, "reference_gemm_calls": ref_calls, "rows": rows,
            "sha256": {name: {file: sha256(path / file) for file in
                                  ("workload.json", "routing.json", "logits.f32")}
                       for name, path in (("amx", amx_path), ("reference", reference_path))}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("amx", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--atol", type=float, default=0.02)
    p.add_argument("--rtol", type=float, default=0.002)
    args = p.parse_args()
    if args.atol < 0 or args.rtol < 0 or not math.isfinite(args.atol + args.rtol):
        p.error("tolerances must be finite and nonnegative")
    result = compare(args.amx, args.reference, args.atol, args.rtol)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write("\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
