#!/usr/bin/env python3
"""Build an evidence-checked Stage 5.12 summary without relaxing the LLM gate.

This is an offline report builder. It neither captures a workload nor runs a
simulator. Successful report generation does not mean model acceptance passed.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import shutil

if __package__ in (None, ""):
    import check_stage512_llm_numeric as numeric
    import check_stage512_native_replay as micro
else:
    from . import check_stage512_llm_numeric as numeric
    from . import check_stage512_native_replay as micro

require = micro.require
digest = micro.sha256


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def close(actual, expected, label):
    require(math.isfinite(actual) and math.isfinite(expected)
            and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-15), label + " mismatch")


def test_log(path):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    passed = sum(line.startswith("PASS\t") for line in lines)
    failed = sum(line.startswith("FAIL\t") for line in lines)
    totals = [tuple(map(int, match.groups())) for line in lines
              if (match := re.fullmatch(r"(?:SUMMARY|AMX_SUMMARY|WIDE_SUMMARY)\t(\d+)\t(\d+)", line))]
    require(len(totals) == 3 and sum(a for a, _ in totals) == passed
            and failed == sum(b for _, b in totals) == 0 and passed == 69,
            "incomplete or inconsistent native test log: " + str(path))
    return dict(passed=passed, failed=failed)


def micro_summary(directory, reverify):
    saved = load(directory / "results.json")
    conversion = load(directory / "conversion.json")
    require(saved["passed"] is True and saved["schema"] == "stage512-native-replay-validation-v1",
            "micro replay gate did not pass")
    capture = saved["capture"]
    require(capture["cpu_instructions"] + capture["pim_instructions"] == capture["total_instructions"],
            "micro instruction counts do not conserve")
    require((capture["pim_instructions"], capture["gemv_invocations"], capture["pim_static_pc_sites"]) == (59, 6, 8),
            "unexpected native probe coverage")
    for key in ("cpu_instructions", "pim_instructions", "total_instructions"):
        require(conversion[key] == capture[key], "conversion and micro result disagree: " + key)
    require(conversion["pim_invocations"] == capture["gemv_invocations"], "conversion invocation mismatch")
    audit = capture["normalization_audit"]
    require(audit == conversion["native_pim_validation"], "conversion audit differs from saved result")
    require(sum(audit["pim_pc_counts"].values()) == 59 and len(audit["pim_pc_counts"]) == 8,
            "PIM static PC counts do not conserve")
    require(sum(audit["pim_requests_histogram"].values()) == 59
            and sum(int(size) * count for size, count in audit["pim_requests_histogram"].items())
            == audit["pim_page_split_requests"], "PIM translation histogram does not conserve")
    require(audit["pim_address_operands_with_observed_producer"] == 5 * 59
            and audit["pim_pacc_initialization_operands"] + audit["pim_pacc_carried_raw_operands"] == 2 * 59,
            "PIM producer count mismatch")
    stores = saved["masked_output_store_validation"]
    require(stores["passed"] and stores["exact_once_coverage"] and stores["inactive_lane_bytes"] == 0,
            "masked result store validation failed")
    require(len(stores["invocations"]) == 6 and stores["vmovups_instructions"] == 51
            and stores["output_bytes"] == 3072
            and sum(row["vmovups_instructions"] for row in stores["invocations"]) == 51
            and sum(row["k"] * 4 for row in stores["invocations"]) == 3072,
            "masked store counts do not conserve")
    probe = micro.read_probe_stdout(directory / "kernel-test.log", 59, 6)
    require(probe == saved["functional_validation"], "saved functional probe differs from stdout")
    require(digest(directory / "kernel-test.log") == saved["sha256"]["probe_stdout"], "probe stdout SHA mismatch")
    for role in ("native_ordering", "legacy_ordering"):
        item = saved[role]
        require(item["passed"] and len(item["pim_timeline"]) == 59, "incomplete PIM timing audit")
        require(item["checks"]["gpr_producer_timing_checks"] == 295
                and item["checks"]["pacc_producer_timing_checks"] == 118
                and item["checks"]["pim_translation_request_checks"] == audit["pim_page_split_requests"],
                "replay timing audit counts do not conserve")
    new_cycles, old_cycles = saved["native_ordering"]["cycles"], saved["legacy_ordering"]["cycles"]
    compare = saved["comparison"]
    require(compare["new_cycles"] == new_cycles and compare["legacy_cycles"] == old_cycles
            and compare["cycle_reduction"] == old_cycles - new_cycles, "micro cycle comparison mismatch")
    close(compare["cycle_reduction_fraction"], (old_cycles - new_cycles) / old_cycles, "cycle reduction fraction")
    close(compare["speedup"], old_cycles / new_cycles, "micro speedup")
    if reverify:
        recalculated = micro.analyze(directory / "mixed-v12.jsonl", directory / "replay-native.json",
            directory / "replay-legacy.json", directory / "kernel-test.log", markers=directory / "markers.jsonl",
            native_config=directory / "native-config.json", legacy_config=directory / "legacy-config.json")
        require(recalculated == saved, "fresh full-evidence replay audit differs from saved result")
        verification = "recomputed from full local trace, sidecar, both replay timelines, configs and probe stdout"
    else:
        verification = "saved result internal conservation plus conversion/stdout/test-log checks; full replay artifacts not present locally"
    return dict(capture_id=directory.name, passed=True, verification=verification,
                trace_sha256=saved["sha256"]["trace"], cpu_instructions=capture["cpu_instructions"],
                pim_instructions=59, gemv_invocations=6, native_pim_validation=audit,
                masked_output_stores={key: stores[key] for key in
                                      ("vmovups_instructions", "output_bytes", "exact_once_coverage", "inactive_lane_bytes")},
                native_checks=saved["native_ordering"]["checks"], legacy_checks=saved["legacy_ordering"]["checks"],
                comparison=compare,
                release_tests=test_log(directory / "tests-release.log"),
                sanitizer_tests=test_log(directory / "tests-sanitizers.log"))


def numeric_summary(directory, diagnostic_dir):
    saved, plan = load(directory / "results.json"), load(directory / "run-plan.json")
    require(plan["atol"] == numeric.ATOL and plan["rtol"] == numeric.RTOL
            and saved["atol"] == numeric.ATOL and saved["rtol"] == numeric.RTOL,
            "LLM acceptance thresholds were changed")
    ref, ref_routes, expected = numeric.load_case(directory / "cpu-reference", False)
    native, native_routes, actual = numeric.load_case(directory / "native-pim", True)
    fields = ("prompt_token_ids", "decode_input_token_ids", "vocab_size", "logits_rows", "warmup_decode_tokens",
              "measured_decode_tokens", "context_capacity", "threads", "pim_accumulator_pairs", "pim_matrix_layout")
    for field in fields:
        require(native[field] == ref[field], "LLM arms differ: " + field)
    require([int(value) for value in (directory / "teacher.ids").read_text().split()]
            == ref["decode_input_token_ids"], "teacher IDs do not match numerical comparison")
    signature_fields = ("route", "phase", "weight_type", "input_type", "reduction", "outputs", "tokens", "batches", "calls", "macs")
    signatures = lambda routing: sorted(tuple(row[key] for key in signature_fields) for row in routing["records"])
    require(signatures(native_routes) == signatures(ref_routes), "operator routes differ between numerical arms")
    rows = numeric.compare_rows(actual, expected, ref["vocab_size"], numeric.ATOL, numeric.RTOL)
    require(len(rows) == len(saved["rows"]) == 3, "incomplete LLM rows")
    for actual_row, saved_row in zip(rows, saved["rows"]):
        for field in ("row", "phase", "outside_tolerance", "native_argmax", "reference_argmax", "argmax_equal"):
            require(actual_row[field] == saved_row[field], "saved logit metrics differ: " + field)
        close(actual_row["max_abs_error"], saved_row["max_abs_error"], "logit maximum error")
    outside = sum(row["outside_tolerance"] for row in rows)
    passed = all(row["outside_tolerance"] == 0 and row["argmax_equal"] for row in rows)
    require(saved["passed"] is passed and saved["total_outside_tolerance"] == outside
            and saved["compared_logits"] == len(actual), "LLM strict gate does not match raw logits")
    close(saved["max_abs_error"], max(row["max_abs_error"] for row in rows), "LLM aggregate maximum error")
    hashes = {}
    for role, native_role, path in (("cpu_reference", False, directory / "cpu-reference"),
                                     ("native_pim", True, directory / "native-pim"),
                                     ("cpu_reference_pin", False, directory / "cpu-reference-pin"),
                                     ("native_pim_diagnostic", True, diagnostic_dir)):
        workload, routing = load(path / "workload.json"), load(path / "routing.json")
        require(workload["passed"] and workload["traced"] is False
                and routing["native_pim_loop_enabled"] is native_role
                and routing["native_pim_coverage_ok"] and routing["overflow"] == 0,
                "incomplete control workload: " + role)
        require(signatures(routing) == signatures(native_routes), "control operator routes differ: " + role)
        for field in fields:
            require(workload[field] == native[field], "control inputs/config differ: " + role + ":" + field)
        hashes[role] = digest(path / "logits.f32")
        require((path / "logits.f32").stat().st_size == len(actual) * 4, "control logit size mismatch")
        if role in saved["sha256"]:
            for filename, expected_sha in saved["sha256"][role].items():
                require(digest(path / filename) == expected_sha, "saved LLM evidence SHA mismatch")
    require(hashes["cpu_reference"] == hashes["cpu_reference_pin"], "Pin CPU-reference control changed logits")
    require(hashes["native_pim"] == hashes["native_pim_diagnostic"], "per-GEMV diagnostic changed native logits")
    require(saved["full_cpu_trace_collected"] is False and saved["simulator_replay_performed"] is False,
            "numeric smoke unexpectedly claimed formal trace/replay")
    return dict(strict_gate_passed=passed, thresholds=dict(atol=numeric.ATOL, rtol=numeric.RTOL),
                scope=saved["scope"], compared_logits=len(actual), total_outside_tolerance=outside,
                max_abs_error=max(row["max_abs_error"] for row in rows), all_rows_top1_equal=all(row["argmax_equal"] for row in rows),
                native_pim_completed_calls=native_routes["native_pim_completed_calls"],
                native_pim_emulated_markers=native_routes["native_pim_emulated_markers"],
                rows=[{key: row[key] for key in ("row", "phase", "max_abs_error", "outside_tolerance", "argmax_equal")}
                      for row in rows],
                controls=dict(cpu_reference_with_pin_bitwise_identical=True,
                              native_with_diagnostic_bitwise_identical=True, logits_sha256=hashes),
                formal_llm_trace_collected=False, formal_llm_replay_performed=False), native_routes


def diagnostic_summary(path, native_routes):
    records = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    require(len(records) >= 3 and records[0].get("event") == "metadata"
            and records[0].get("schema") == "stage512-same-input-gemv-diagnostic-v1"
            and records[-1].get("event") == "summary", "incomplete diagnostic metadata/final summary")
    metadata, saved = records[0], records[-1]
    calls = records[1:-1]
    require(all(row.get("event") == "gemv" for row in calls), "diagnostic contains misplaced summary or unknown records")
    require(all(row["call_index"] == index for index, row in enumerate(calls, 1)), "diagnostic call sequence gap")
    require(len({row["invocation_id"] for row in calls}) == len(calls), "duplicate diagnostic invocation")
    require(metadata.get("output_not_modified") is True and saved.get("output_not_modified") is True
            and all(row.get("output_not_modified") is True for row in calls), "diagnostic modified model output")
    totals = {"calls": len(calls), "outputs_compared": sum(row["k"] for row in calls),
              "outside_diagnostic_tolerance": sum(row["outside_diagnostic_tolerance"] for row in calls),
              "native_vs_scalar_tile_bitwise_mismatches": sum(row["native_vs_scalar_tile_bitwise_mismatches"] for row in calls)}
    for key, value in totals.items():
        require(saved[key] == value, "diagnostic final summary does not conserve " + key)
    require(totals["calls"] == native_routes["native_pim_completed_calls"] == 426
            and totals["outputs_compared"] == 462144, "unexpected diagnostic workload coverage")
    expected_markers = sum(((row["m"] + 31) // 32) * ((row["k"] + 31) // 32) for row in calls)
    require(expected_markers == native_routes["native_pim_emulated_markers"], "diagnostic dimensions do not explain native marker count")
    shapes = Counter((row["m"], row["k"]) for row in calls)
    route_shapes = Counter()
    for row in native_routes["records"]:
        if row["route"] == "pim_bf16_gemv":
            route_shapes[(row["reduction"], row["outputs"])] += row["calls"]
    require(shapes == route_shapes, "diagnostic shape/call counts differ from model routes")
    for row in calls:
        require(row["matrix_type"] == row["actual_vector_type"] == "bf16" and row["output_type"] == "f32"
                and row["matrix_nb0"] == 2 and row["output_nb0"] == 4
                and row["matrix_nb1"] == row["ldm"] * 2 and row["actual_vector_bytes"] == row["m"] * 2,
                "diagnostic operand layout/type mismatch")
        require(0 <= row["outside_diagnostic_tolerance"] <= row["k"]
                and 0 <= row["native_vs_scalar_tile_bitwise_mismatches"] <= row["k"], "invalid diagnostic mismatch count")
    for field, mismatch in (("first_bitwise_difference", "bitwise_different_outputs"),
                            ("first_outside_tolerance", "outside_diagnostic_tolerance"),
                            ("first_scalar_tile_mismatch", "native_vs_scalar_tile_bitwise_mismatches")):
        first = next((row for row in calls if row[mismatch]), None)
        require(saved[field + "_invocation"] == (first["invocation_id"] if first else 0)
                and saved[field + "_tensor"] == (first["tensor"] if first else ""), "diagnostic first-mismatch metadata differs")
    worst = max(calls, key=lambda row: row["max_abs_error"])
    close(saved["max_abs_native_vs_ggml"], worst["max_abs_error"], "diagnostic worst error")
    require(saved["worst_invocation"] == worst["invocation_id"] and saved["worst_tensor"] == worst["tensor"],
            "diagnostic worst invocation differs")
    return dict(**totals, derived_pim_markers=expected_markers,
                same_tile_contract_bitwise_passed=totals["native_vs_scalar_tile_bitwise_mismatches"] == 0,
                same_input_cpu_reference_within_diagnostic_tolerance=totals["outside_diagnostic_tolerance"] == 0,
                diagnostic_thresholds={key: metadata[key] for key in ("diagnostic_atol", "diagnostic_rtol")},
                max_abs_native_vs_cpu_reference=worst["max_abs_error"],
                max_abs_native_vs_scalar_tile=max(row["native_vs_scalar_tile_max_abs"] for row in calls),
                max_abs_native_vs_fp64=max(row["native_vs_fp64_max_abs"] for row in calls),
                bitwise_different_from_cpu_reference_outputs=sum(row["bitwise_different_outputs"] for row in calls),
                shapes=[dict(m=m, k=k, calls=count) for (m, k), count in sorted(shapes.items())],
                mxcsr_values=sorted({row["mxcsr"] for row in calls}),
                mxcsr_rounding_ftz_daz_control_bits=sorted({row["mxcsr"] & 0xe040 for row in calls}),
                final_summary_complete=True, output_not_modified=True,
                conclusion="Native follows the declared FP32 tile arithmetic exactly on these actual inputs. This does not waive the failed end-to-end LLM gate.")


def wrapper_diagnostic_tests(log_path, wrapper_source):
    log = Path(log_path).read_text(encoding="utf-8")
    names = re.findall(r"^\d+/4 Test #\d+:\s+(\S+)\s+\.+\s+Passed", log, flags=re.MULTILINE)
    expected = {"native_gemv_wrapper_failclosed", "gemv_diagnostic_no_output_mutation",
                "gemv_diagnostic_rejects_timing_trace", "gemv_diagnostic_default_off"}
    require(len(names) == 4 and set(names) == expected
            and "100% tests passed, 0 tests failed out of 4" in log,
            "incomplete wrapper/diagnostic CTest evidence")
    source = Path(wrapper_source).read_text(encoding="utf-8")
    require(re.search(r"test_case\s*<\s*9\s*;", source) is not None,
            "wrapper subcase contract changed; inspect and update summary")
    return dict(ctest_passed=4, ctest_failed=0, test_names=names,
                wrapper_stub_cases=9, diagnostic_guard_cases=3,
                scope="wrapper failure handling and diagnostic guards, not native arithmetic or full LLM correctness")


def summarize(artifact_root, repo_root):
    v2 = micro_summary(artifact_root / "validation-v2", True)
    v4 = micro_summary(artifact_root / "validation-v4", True)
    require(v2["trace_sha256"] != v4["trace_sha256"], "expected two distinct micro captures; do not mix their cycle counts")
    provenance = load(artifact_root / "validation-v2/build-provenance.json")
    v4_provenance = load(artifact_root / "validation-v4/build-provenance.json")
    for filename, field in (("helper-test.json", "helper_release_cases"),
                            ("helper-sanitizers-test.json", "helper_sanitizer_cases")):
        helper = load(artifact_root / "validation-v2" / filename)
        require(helper["passed"] is True and helper["native_marker_execution_tested"] is False
                and helper["schedule_cases"] == provenance[field] == 264, "functional-helper coverage mismatch")
    legacy = load(artifact_root / "legacy-golden.json")
    require(legacy["status"] == "passed" and len(set(legacy["legacy_equal_cases"])) == 9
            and len(legacy["legacy_equal_cases"]) == provenance["legacy_golden_configurations"], "legacy regression gate mismatch")
    llm, routes = numeric_summary(artifact_root / "llm-numeric-v1", artifact_root / "llm-gemv-diagnostic-v1")
    diagnostic = diagnostic_summary(artifact_root / "llm-gemv-diagnostic-v1/gemv.jsonl", routes)
    wrappers = wrapper_diagnostic_tests(artifact_root / "wrapper-diagnostic-tests-v1.log",
                                       repo_root / "integrations/llama_cpp/stage512/tests/wrapper_test.cpp")
    evidence = []
    for directory in (artifact_root / "validation-v2", artifact_root / "validation-v4",
                      artifact_root / "llm-numeric-v1", artifact_root / "llm-gemv-diagnostic-v1"):
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                evidence.append(dict(path=path.resolve().relative_to(repo_root).as_posix(), bytes=path.stat().st_size,
                                     sha256=digest(path)))
    for path in (artifact_root / "legacy-golden.json", artifact_root / "wrapper-diagnostic-tests-v1.log",
                 repo_root / "integrations/llama_cpp/stage512/tests/wrapper_test.cpp"):
        evidence.append(dict(path=path.resolve().relative_to(repo_root).as_posix(), bytes=path.stat().st_size,
                             sha256=digest(path)))
    # The current artifacts are expected to retain the failed strict gate. A
    # future repaired run must use a new acceptance report/version, not rewrite
    # this evidence as though the original LLM smoke passed.
    require(llm["strict_gate_passed"] is False, "this snapshot expects the recorded failed LLM gate")
    return dict(schema="stage512-acceptance-summary-v1", status="micro_verified_llm_strict_gate_failed",
                all_required_gates_passed=False, accepted_for_formal_llm_experiments=False,
                scope="native front-end and address-dependent ideal-coherence repair; bounded micro and short LLM numerical diagnostics",
                gates=dict(native_micro_kernel_and_replay=True, legacy_configuration_regression=True,
                           actual_input_same_tile_numeric_contract=diagnostic["same_tile_contract_bitwise_passed"],
                           strict_end_to_end_llm_numeric=False, formal_llm_trace_replay_completed=False),
                micro_captures=[v2, v4], micro_comparison_rule="Compare new versus legacy only within one capture. Do not mix v2 and v4 cycle counts or treat micro speedup as LLM speedup.",
                legacy_regression=legacy, functional_helper=dict(release_cases=264, sanitizer_cases=264,
                                                                native_loop_execution_not_established_by_helper_alone=True),
                v2_build_provenance=provenance, v4_build_provenance=v4_provenance,
                wrapper_and_diagnostic_tests=wrappers, llm_numeric_smoke=llm, same_input_gemv_diagnostic=diagnostic,
                remaining_work=["Resolve the failed strict end-to-end LLM numerical gate or explicitly agree a new acceptance contract before formal experiments.",
                                "Do not silently alter the fixed PIM arithmetic contract to imitate a CPU dot-product implementation.",
                                "No complete Stage5.12 LLM timing trace or simulator replay has been produced by these diagnostic runs."],
                model_boundaries=["CPU/PIM visibility after CPU data completion is idealized; no full hardware coherence/fence protocol is claimed.",
                                  "PIM latency remains a modeling assumption; native front-end capture does not calibrate PIM hardware.",
                                  "Real loop/branch instructions are now captured, but the simulator's branch predictor/instruction fetch assumptions still apply."],
                evidence=evidence)


def main():
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=repo / "artifacts/stage512")
    parser.add_argument("--output-dir", type=Path, default=repo / "reports/stage512-native-frontend")
    args = parser.parse_args()
    artifact_root, output = args.artifacts.resolve(), args.output_dir.resolve()
    require(output != artifact_root and artifact_root not in output.parents, "report must not overwrite artifact evidence")
    result = summarize(artifact_root, repo)
    output.mkdir(parents=True, exist_ok=True)
    # Small original acceptance records accompany the compact summary; raw
    # logits/traces/replays remain in artifacts and are indexed by SHA above.
    copies = {"llm-numeric-results.json": artifact_root / "llm-numeric-v1/results.json",
              "legacy-golden.json": artifact_root / "legacy-golden.json",
              "micro-v2-build-provenance.json": artifact_root / "validation-v2/build-provenance.json",
              "micro-v4-build-provenance.json": artifact_root / "validation-v4/build-provenance.json"}
    bundled = []
    for name, source in copies.items():
        destination = output / name
        shutil.copyfile(source, destination)
        bundled.append(dict(path=destination.relative_to(repo).as_posix(), sha256=digest(destination)))
    result["bundled_small_evidence"] = bundled
    result["summary_generator"] = dict(path=Path(__file__).resolve().relative_to(repo).as_posix(), sha256=digest(__file__))
    with (output / "results.json").open("w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"status": result["status"], "all_required_gates_passed": False,
                      "micro_captures": len(result["micro_captures"]),
                      "llm_strict_gate_passed": result["llm_numeric_smoke"]["strict_gate_passed"],
                      "diagnostic": {key: result["same_input_gemv_diagnostic"][key] for key in
                                     ("calls", "outputs_compared", "native_vs_scalar_tile_bitwise_mismatches")},
                      "output": str(output / "results.json")}, indent=2))
    return 0  # Report successfully built; gates intentionally remain explicit.


if __name__ == "__main__":
    raise SystemExit(main())
