#!/usr/bin/env python3
"""Validate the Stage 5.15 long trace and run the four prioritized replays."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import time


CASES = {
    "none": 2,
    "pim_l1_hit": 3,
    "pim_atp_sbfp_filter_off": 4,
    "pim_pc_stride_filter_on": 5,
}
TIMEOUT_SECONDS = 36 * 3600
ADDRESS_SPACE_BYTES = 12 * 1024**3
OUTPUT_FILE_BYTES = 1024**3


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, value) -> None:
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def recorded_hashes(path: Path) -> dict[str, str]:
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        checksum, name = line.split(maxsplit=1)
        result[str(Path(name).resolve())] = checksum
    return result


def child_limits() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (ADDRESS_SPACE_BYTES, ADDRESS_SPACE_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_FILE_BYTES, OUTPUT_FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def validate_capture(capture: Path) -> tuple[dict, dict]:
    require((capture / "phase.txt").read_text().strip() == "complete", "capture phase is not complete")
    require((capture / "exit-state.tsv").read_text().strip() == "complete\t0", "capture exit state failed")
    require((capture / "conversion.err").stat().st_size == 0, "conversion emitted stderr")

    plan = read(capture / "capture-plan.json")
    coverage = read(capture / "capture-check.json")
    conversion = read(capture / "conversion.json")
    workload = read(capture / "workload.json")
    reference = read(capture / "reference/workload.json")
    routing = read(capture / "routing.json")
    reference_routing = read(capture / "reference/routing.json")
    teacher = [int(x) for x in (capture / "teacher.ids").read_text().splitlines()]

    require(plan["warmup"] == 8 and plan["measured"] == 32, "capture plan is not 8+32")
    require(plan["fixed_teacher_inputs"] is True, "teacher input was not fixed")
    require(len(teacher) == 40, "teacher stream is not 40 decode tokens")
    require(workload["passed"] and reference["passed"], "decode workload failed")
    require(not workload.get("eos_early", False) and not reference.get("eos_early", False), "early EOS")
    require(workload["completed_decode_tokens"] == reference["completed_decode_tokens"] == 40,
            "decode token count changed")
    require(workload["decode_input_token_ids"] == reference["decode_input_token_ids"] == teacher,
            "captured decode did not use the fixed teacher stream")
    require(workload["kv_cache_type"] == reference["kv_cache_type"] == "f32", "KV cache type changed")
    require(routing["schema"] == "stage513-capture-routing" and
            routing["coverage_source"] == "Pin native-boundary observer",
            "captured routing metadata changed")
    require(not reference_routing["overflow"], "reference routing log overflowed")
    require(any(x["route"] == "amx_bf16_gemm" for x in reference_routing["records"]), "no GEMV coverage")
    require(not any(x["route"] in ("amx_error", "reference_bf16_gemm") or
                    (x["route"] == "cpu_fallback" and x["weight_type"] == "bf16")
                    for x in reference_routing["records"]), "invalid BF16 GEMV routing")

    require(coverage["status"] == "capture_coverage_passed_not_model_numeric_certification",
            "capture coverage gate failed")
    require(coverage["decode_windows"] == 40 and coverage["same_input_shape_coverage"] is True,
            "capture coverage is incomplete")
    require(coverage["observer_amx_calls_including_prefill"] > 0, "observer saw no AMX GEMV calls")
    require(conversion["schema"] == "pim-mixed-trace-v12", "wrong trace schema")
    require(conversion["cpu_instructions"] == coverage["cpu_instructions"], "CPU instruction mismatch")
    require(conversion["pim_instructions"] == coverage["pim_instructions"], "PIM instruction mismatch")
    require(conversion["pim_invocations"] == coverage["pim_invocations"], "PIM invocation mismatch")
    require(conversion["total_instructions"] ==
            conversion["cpu_instructions"] + conversion["pim_instructions"], "total instruction mismatch")

    windows = conversion["decode_windows"]
    require(len(windows) == 40, "conversion did not preserve 40 windows")
    require([x["decode_index"] for x in windows] == list(range(40)), "decode indices are not contiguous")
    require([x["phase"] for x in windows] == ["warmup"] * 8 + ["measured"] * 32,
            "warmup/measurement boundary changed")
    require(all(x["begin_event_seq"] < x["end_event_seq"] for x in windows), "empty decode window")
    require(all(windows[i]["end_event_seq"] < windows[i + 1]["begin_event_seq"]
                for i in range(39)), "decode windows overlap")
    require(conversion["measurement_begin_event_seq"] < windows[8]["begin_event_seq"] and
            conversion["measurement_begin_event_seq"] > windows[7]["end_event_seq"],
            "measurement marker is outside the 8/32 boundary")

    native_validation = conversion["native_pim_validation"]
    require(native_validation["status"] == "passed", "native PIM validation failed")
    require(native_validation["pim_static_pc_sites"] == 4 and
            native_validation["repeated_pim_pc_sites"] == 4, "PIM PC coverage changed")
    require(sum(native_validation["pim_pc_counts"].values()) == conversion["pim_instructions"],
            "PIM PC counts do not conserve instructions")
    require(sum(native_validation["pim_requests_histogram"].values()) == conversion["pim_instructions"],
            "PIM request histogram does not conserve instructions")
    weighted_requests = sum(int(size) * count
                            for size, count in native_validation["pim_requests_histogram"].items())
    require(weighted_requests == native_validation["pim_page_split_requests"],
            "PIM page-split requests do not conserve")

    native = (capture / "native.jsonl.gz").resolve()
    mixed = (capture / "mixed-v12.jsonl.gz").resolve()
    markers = (capture / "markers.jsonl").resolve()
    hashes = recorded_hashes(capture / "trace.sha256")
    require(set(hashes) == {str(native), str(mixed), str(markers)}, "trace hash manifest is incomplete")
    require(native.stat().st_size == coverage["trace_bytes"], "native trace size changed")
    require(mixed.stat().st_size > 0 and markers.stat().st_size > 0, "converted trace output is empty")

    accepted = {
        "status": "passed",
        "scope": "trace integrity and replay accounting; not model numerical equivalence",
        "fixed_teacher_tokens": len(teacher),
        "warmup_windows": 8,
        "measured_windows": 32,
        "cpu_instructions": conversion["cpu_instructions"],
        "pim_instructions": conversion["pim_instructions"],
        "total_instructions": conversion["total_instructions"],
        "pim_invocations": conversion["pim_invocations"],
        "pim_page_split_requests": weighted_requests,
        "mixed_trace_bytes": mixed.stat().st_size,
        "mixed_trace_sha256": hashes[str(mixed)],
        "gzip_validation": "passed by the capture launcher before phase=complete and trace.sha256",
        "strict_model_numeric_gate": coverage["strict_model_numeric_gate"],
        "formal_steady_state_claim": False,
    }
    return conversion, accepted


def validate_replay(folder: Path, conversion: dict, config: dict) -> dict:
    payload = read(folder / "replay.json")
    summary = payload["summary"]
    measurement = summary["measurement"]
    total = conversion["total_instructions"]
    boundary = conversion["measurement_begin_event_seq"]

    require(summary["status"] == "passed", "simulator summary did not pass")
    require(summary["instructions"] == summary["retired"] == total, "instruction loss")
    require(summary["decode_windows"] == conversion["decode_windows"], "decode windows changed")
    require(measurement["warmup_instructions"] == boundary, "warmup boundary changed")
    require(measurement["instructions"] == measurement["retired"] == total - boundary,
            "measured instruction count changed")
    require(summary["translation_requests"] == summary["translation_responses"],
            "full-trace translation conservation failed")
    require(measurement["translation_requests"] == measurement["translation_responses"],
            "measured translation conservation failed")
    require(summary["data_requests"] == summary["data_responses"], "full-trace data conservation failed")
    require(measurement["data_requests"] == measurement["data_responses"],
            "measured data conservation failed")
    require(summary["translation_bottleneck"]["pim_instructions"] == conversion["pim_instructions"],
            "PIM instruction count changed")
    require(summary["pim_issued"] == conversion["pim_instructions"], "PIM issue count changed")
    require(summary["memory_ordering"] == config["pim"]["memory_ordering"], "ordering changed")
    require(summary["prefetch"]["policy"] == config["translation_prefetch"]["policy"],
            "prefetch policy changed")
    if config["pim"].get("pim_perfect_l1"):
        # perfect_l1_counterfactual reports the separate global CPU+PIM ideal
        # mode.  A PIM-only counterfactual deliberately leaves that flag false;
        # validate its observable translation behavior instead.
        require(summary["pim_perfect_l1_counterfactual"] is True,
                "PIM-only L1 counterfactual was not active")
        pim_translation = summary["translation_bottleneck"]["pim"]
        require(pim_translation["requests"] == pim_translation["completed"],
                "PIM L1 counterfactual lost translation responses")
        require(pim_translation["l1_dtlb_hits"] == pim_translation["requests"] and
                pim_translation["l1_dtlb_misses"] == 0 and
                pim_translation["prefetch_buffer_hits"] == 0 and
                pim_translation["stlb_hits"] == 0 and
                pim_translation["stlb_misses"] == 0,
                "PIM L1 counterfactual did not force every PIM translation to L1")
        measured_pim_translation = measurement["translation"]["pim"]
        require(measured_pim_translation["requests"] == measured_pim_translation["completed"] and
                measured_pim_translation["l1_dtlb_hits"] == measured_pim_translation["requests"] and
                measured_pim_translation["l1_dtlb_misses"] == 0 and
                measured_pim_translation["prefetch_buffer_hits"] == 0 and
                measured_pim_translation["stlb_hits"] == 0 and
                measured_pim_translation["stlb_misses"] == 0,
                "measured PIM translations were not entirely L1 hits")
        critical = measurement["pim_critical_subaddress"]
        require(critical["path_counts"] == {"l1": critical["instructions"]},
                "PIM L1 counterfactual critical path was not entirely L1")

    return {
        "status": "passed",
        "checked": [
            "retirement",
            "decode_windows",
            "8_to_32_measurement_boundary",
            "translation_conservation",
            "data_conservation",
            "PIM_instruction_and_issue_counts",
            "policy_and_ordering",
        ],
        "scope": "replay accounting, not model numerical equivalence",
    }


def metrics(folder: Path) -> dict:
    summary = read(folder / "replay.json")["summary"]
    measured = summary["measurement"]
    prefetch = measured["prefetch"]
    return {
        "cycles": measured["cycles"],
        "instructions": measured["instructions"],
        "pim_translation_cycles_avg": measured["pim_critical_subaddress"]["all_translation_cycles"]["avg"],
        "pim_translation_cycles_p50": measured["pim_critical_subaddress"]["all_translation_cycles"]["p50"],
        "pim_translation_cycles_p95": measured["pim_critical_subaddress"]["all_translation_cycles"]["p95"],
        "prefetch_policy": prefetch["policy"],
        "prefetch_issued": prefetch["issued"],
        "prefetch_outcomes": prefetch["outcomes"],
        "prefetch_useful_by_consumer": prefetch["useful_by_consumer"],
        "timely_lead_cycles": prefetch["timely_lead_cycles"],
    }


def prepare(args) -> tuple[dict, dict]:
    capture = args.capture.resolve()
    output = args.output.resolve()
    binary = args.binary.resolve()
    mmu = args.mmu.resolve()
    source_configs = args.source_configs.resolve()
    validation_root = args.validation_root.resolve()

    require(not output.exists(), f"refusing existing output directory: {output}")
    require(shutil.disk_usage(capture).free > 100 * 1024**3, "less than 100 GiB disk headroom")
    require((validation_root / "status.txt").read_text().strip() == "validated", "optimized build not validated")
    require(read(validation_root / "micro-equality.json")["passed"] is True, "micro equality failed")
    require(read(validation_root / "policy-equality/validation.json")["status"] == "passed",
            "policy equality failed")
    require(binary == validation_root / "native-release/pim_ooo", "wrong optimized binary")
    require(binary.is_file() and os.access(binary, os.X_OK), "simulator binary is not executable")
    require(mmu.is_file(), "MMU configuration missing")
    require(set(CASES.values()).issubset(os.sched_getaffinity(0)), "requested CPUs are not allowed")

    conversion, accepted = validate_capture(capture)
    output.mkdir(parents=True)
    configs = {}
    for name in CASES:
        config = copy.deepcopy(read(source_configs / name / "config.json"))
        config["scope"] = "complete fixed-input 8 warmup + 32 measured decode; numeric gate not certified"
        folder = output / name
        folder.mkdir()
        write(folder / "config.json", config)
        write(folder / "state.json", {"status": "pending"})
        configs[name] = config

    hashes = recorded_hashes(capture / "trace.sha256")
    trace = (capture / "mixed-v12.jsonl.gz").resolve()
    manifest = {
        "schema": "stage515-long-replay-plan-v1",
        "status": "prepared",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "capture": str(capture),
        "capture_validation": str(output / "trace-validation.json"),
        "trace": str(trace),
        "trace_sha256": hashes[str(trace)],
        "trace_bytes": trace.stat().st_size,
        "binary": str(binary),
        "binary_sha256": digest(binary),
        "mmu": str(mmu),
        "mmu_sha256": digest(mmu),
        "cases": list(CASES),
        "case_cpus": CASES,
        "config_sha256": {},
        "concurrent_workers": 4,
        "per_case_timeout_seconds": TIMEOUT_SECONDS,
        "per_case_address_space_gib": ADDRESS_SPACE_BYTES // 1024**3,
        "per_output_file_gib": OUTPUT_FILE_BYTES // 1024**3,
        "total_instructions": conversion["total_instructions"],
        "decode_windows": conversion["decode_windows"],
        "measurement_begin_event_seq": conversion["measurement_begin_event_seq"],
        "strict_numeric_passed": False,
        "formal_steady_state_claim": False,
        "excluded_case": "pim_pc_stride_filter_off (not launched: long-window audit memory risk)",
        "source_script_sha256": digest(Path(__file__).resolve()),
    }
    manifest["config_sha256"] = {name: digest(output / name / "config.json") for name in CASES}
    write(output / "trace-validation.json", accepted)
    write(output / "manifest.json", manifest)
    (output / "phase.txt").write_text("prepared\n", encoding="utf-8")
    return conversion, manifest


def launch(args) -> None:
    conversion, manifest = prepare(args)
    output = args.output.resolve()
    binary = Path(manifest["binary"])
    mmu = Path(manifest["mmu"])
    trace = Path(manifest["trace"])
    processes = {}
    logs = {}

    (output / "phase.txt").write_text("replay\n", encoding="utf-8")
    for name, cpu in CASES.items():
        folder = output / name
        command = [
            "/usr/bin/time", "-v", "-o", str(folder / "resources.txt"),
            "timeout", "--signal=TERM", "--kill-after=30s", f"{TIMEOUT_SECONDS}s",
            "taskset", "-c", str(cpu), str(binary), str(folder / "config.json"),
            str(mmu), str(trace), str(folder / "replay.json"),
        ]
        log = (folder / "replay.log").open("x", encoding="utf-8")
        process = subprocess.Popen(command, stdout=log, stderr=log, preexec_fn=child_limits,
                                   start_new_session=True)
        logs[name] = log
        processes[name] = process
        write(folder / "process.json", {"pid": process.pid, "cpu": cpu, "command": command})
        write(folder / "state.json", {"status": "running", "pid": process.pid,
                                      "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})

    write(output / "launcher-state.json", {"status": "running",
                                            "pids": {name: p.pid for name, p in processes.items()}})
    pending = set(processes)
    while pending:
        for name in list(pending):
            process = processes[name]
            rc = process.poll()
            if rc is None:
                continue
            logs[name].close()
            pending.remove(name)
            folder = output / name
            if rc != 0:
                write(folder / "state.json", {"status": "failed", "returncode": rc,
                                              "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
                continue
            try:
                config = read(folder / "config.json")
                checked = validate_replay(folder, conversion, config)
                checked["replay_sha256"] = digest(folder / "replay.json")
                write(folder / "validation.json", checked)
                write(folder / "state.json", {"status": "passed",
                                              "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
            except Exception as error:
                write(folder / "state.json", {"status": "failed", "error": str(error),
                                              "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        if pending:
            time.sleep(30)

    states = {name: read(output / name / "state.json") for name in CASES}
    results = {
        "schema": "stage515-long-replay-results-v1",
        "status": "completed" if all(x["status"] == "passed" for x in states.values()) else "partial_failure",
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "strict_numeric_passed": False,
        "formal_steady_state_claim": False,
        "cases": {},
    }
    baseline_cycles = metrics(output / "none")["cycles"] if states["none"]["status"] == "passed" else None
    for name, state in states.items():
        entry = {"state": state}
        if state["status"] == "passed":
            entry["metrics"] = metrics(output / name)
            if baseline_cycles is not None:
                entry["speedup_vs_none"] = baseline_cycles / entry["metrics"]["cycles"]
                entry["cycle_saving_percent"] = 100 * (baseline_cycles - entry["metrics"]["cycles"]) / baseline_cycles
        results["cases"][name] = entry
    write(output / "results.json", results)
    final_phase = "complete" if results["status"] == "completed" else "failed"
    (output / "phase.txt").write_text(final_phase + "\n", encoding="utf-8")
    (output / "exit-state.tsv").write_text(f"{final_phase}\t{0 if final_phase == 'complete' else 1}\n",
                                            encoding="utf-8")
    write(output / "launcher-state.json", {"status": results["status"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--source-configs", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--validation-root", type=Path, required=True)
    parser.add_argument("--mmu", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    launch(parser.parse_args())
