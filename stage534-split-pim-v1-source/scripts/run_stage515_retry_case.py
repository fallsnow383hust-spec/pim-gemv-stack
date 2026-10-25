#!/usr/bin/env python3
"""Run and validate one Stage 5.15 case in an immutable retry directory."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import time

import run_stage515_long_replay as common


def limits(address_space_gib: int) -> None:
    address_space = address_space_gib * 1024**3
    resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def main(args) -> None:
    original = args.original.resolve()
    output = args.output.resolve()
    binary = args.binary.resolve()
    validation_root = args.validation_root.resolve()
    common.require(not output.exists(), f"refusing existing retry output: {output}")
    common.require(args.cpu in os.sched_getaffinity(0), "retry CPU is not allowed")
    common.require(args.case in common.CASES, "unknown Stage 5.15 case")

    plan = common.read(original / "manifest.json")
    mmu = Path(plan["mmu"])
    trace = Path(plan["trace"])
    source_config = original / args.case / "config.json"
    common.require((validation_root / "status.txt").read_text().strip() == "validated",
                   "replacement binary validation is incomplete")
    common.require(common.read(validation_root / "micro-equality.json")["passed"] is True,
                   "replacement binary micro equality failed")
    common.require(common.read(validation_root / "policy-equality/validation.json")["status"] == "passed",
                   "replacement binary policy equality failed")
    common.require(binary == validation_root / "native-release/pim_ooo",
                   "replacement binary is outside its validation root")
    common.require(binary.is_file() and os.access(binary, os.X_OK),
                   "replacement binary is not executable")
    common.require(common.digest(mmu) == plan["mmu_sha256"], "MMU config changed")
    common.require(common.digest(source_config) == plan["config_sha256"][args.case], "case config changed")
    common.require(trace.stat().st_size == plan["trace_bytes"], "trace size changed")
    common.require(shutil.disk_usage(original).free > 100 * 1024**3, "insufficient disk headroom")

    output.mkdir(parents=True)
    shutil.copy2(source_config, output / "config.json")
    manifest = {
        "schema": "stage515-long-replay-retry-v1",
        "case": args.case,
        "reason": args.reason,
        "original_output": str(original),
        "original_partial_state": str(original / args.case / "state.json"),
        "original_binary": plan["binary"],
        "original_binary_sha256": plan["binary_sha256"],
        "binary": str(binary),
        "binary_sha256": common.digest(binary),
        "binary_validation_root": str(validation_root),
        "mmu": str(mmu),
        "mmu_sha256": plan["mmu_sha256"],
        "trace": str(trace),
        "trace_sha256": plan["trace_sha256"],
        "trace_bytes": plan["trace_bytes"],
        "config_sha256": common.digest(output / "config.json"),
        "cpu": args.cpu,
        "address_space_gib": args.address_space_gib,
        "timeout_seconds": args.timeout_seconds,
        "strict_numeric_passed": False,
        "formal_steady_state_claim": False,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source_script_sha256": common.digest(Path(__file__).resolve()),
    }
    common.write(output / "manifest.json", manifest)
    common.write(output / "state.json", {"status": "running", "started_at": manifest["started_at"]})
    (output / "phase.txt").write_text("replay\n", encoding="utf-8")

    command = [
        "/usr/bin/time", "-v", "-o", str(output / "resources.txt"),
        "timeout", "--signal=TERM", "--kill-after=30s", f"{args.timeout_seconds}s",
        "taskset", "-c", str(args.cpu), str(binary), str(output / "config.json"),
        str(mmu), str(trace), str(output / "replay.json"),
    ]
    with (output / "replay.log").open("x", encoding="utf-8") as log:
        process = subprocess.Popen(
            command,
            stdout=log,
            stderr=log,
            preexec_fn=lambda: limits(args.address_space_gib),
            start_new_session=True,
        )
        common.write(output / "process.json", {"pid": process.pid, "command": command})
        rc = process.wait()

    if rc != 0:
        common.write(output / "state.json", {
            "status": "failed",
            "returncode": rc,
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        })
        (output / "phase.txt").write_text("failed\n", encoding="utf-8")
        (output / "exit-state.tsv").write_text(f"failed\t{rc}\n", encoding="utf-8")
        raise SystemExit(rc)

    conversion = common.read(Path(plan["capture"]) / "conversion.json")
    checked = common.validate_replay(output, conversion, common.read(output / "config.json"))
    checked["replay_sha256"] = common.digest(output / "replay.json")
    common.write(output / "validation.json", checked)
    result = {
        "schema": "stage515-long-replay-retry-result-v1",
        "status": "passed",
        "case": args.case,
        "metrics": common.metrics(output),
        "strict_numeric_passed": False,
        "formal_steady_state_claim": False,
    }
    common.write(output / "results.json", result)
    common.write(output / "state.json", {
        "status": "passed",
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    })
    (output / "phase.txt").write_text("complete\n", encoding="utf-8")
    (output / "exit-state.tsv").write_text("complete\t0\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--validation-root", type=Path, required=True)
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--address-space-gib", type=int, default=24)
    parser.add_argument("--timeout-seconds", type=int, default=36 * 3600)
    parser.add_argument("--reason", required=True)
    main(parser.parse_args())
