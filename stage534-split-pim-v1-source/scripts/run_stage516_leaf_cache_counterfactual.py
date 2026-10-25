#!/usr/bin/env python3
"""Run one validated Stage 5.15 PIM page-walk counterfactual."""

from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import time

import run_stage515_long_replay as common


CASES = {
    "pim_perfect_pwc": "pim_perfect_pwc",
    "pim_leaf_pte_l1_hit": "pim_leaf_pte_l1_hit",
    "pim_leaf_pte_l2_hit": "pim_leaf_pte_l2_hit",
    "pim_leaf_pte_llc_hit": "pim_leaf_pte_llc_hit",
}

CACHE_TIERS = {
    "pim_leaf_pte_l1_hit": "l1d",
    "pim_leaf_pte_l2_hit": "l2",
    "pim_leaf_pte_llc_hit": "llc",
}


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
    common.require(not output.exists(), f"refusing existing output: {output}")
    common.require(args.case in CASES, "unknown walk counterfactual")
    common.require(args.cpu in os.sched_getaffinity(0), "requested CPU is not allowed")
    common.require((validation_root / "status.txt").read_text().strip() == "validated",
                   "walk-counterfactual binary validation is incomplete")
    common.require(common.read(validation_root / "micro-equality.json")["passed"] is True,
                   "legacy equality failed")
    common.require(common.read(validation_root / "policy-equality/validation.json")["status"] == "passed",
                   "policy equality failed")
    common.require(common.read(validation_root / "counterfactual-probe/validation.json")["status"] == "passed",
                   "counterfactual probe failed")
    common.require(binary == validation_root / "native-release/pim_ooo" and binary.is_file(),
                   "wrong validated binary")

    plan = common.read(original / "manifest.json")
    mmu = Path(plan["mmu"])
    trace = Path(plan["trace"])
    baseline_config = original / "none/config.json"
    common.require(common.digest(mmu) == plan["mmu_sha256"], "MMU config changed")
    common.require(common.digest(baseline_config) == plan["config_sha256"]["none"],
                   "baseline config changed")
    common.require(trace.stat().st_size == plan["trace_bytes"], "trace size changed")
    common.require(shutil.disk_usage(original).free > 100 * 1024**3, "insufficient disk headroom")

    config = copy.deepcopy(common.read(baseline_config))
    config["pim"][CASES[args.case]] = True
    if args.case in CACHE_TIERS:
        tier = CACHE_TIERS[args.case]
        config["pim"][f"{args.case}_latency"] = config["memory_hierarchy"][tier]["hit_latency"]
    config["scope"] = "complete fixed-input 8 warmup + 32 measured decode; walk counterfactual; numeric gate not certified"

    output.mkdir(parents=True)
    common.write(output / "config.json", config)
    manifest = {
        "schema": "stage516-leaf-cache-latency-counterfactual-v1",
        "case": args.case,
        "semantics": (
            "PIM TLB miss retains PTW queue and walker; every available non-leaf paging-structure pointer hits; leaf PTE remains real"
            if args.case == "pim_perfect_pwc" else
            f"PIM TLB miss retains upper page-table reads, PTW queue and walker; only the functional leaf PTE returns at fixed {CACHE_TIERS[args.case]} hit latency"
        ),
        "original_output": str(original),
        "baseline_config": str(baseline_config),
        "baseline_config_sha256": common.digest(baseline_config),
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
        process = subprocess.Popen(command, stdout=log, stderr=log,
                                   preexec_fn=lambda: limits(args.address_space_gib), start_new_session=True)
        common.write(output / "process.json", {"pid": process.pid, "command": command})
        rc = process.wait()
    if rc != 0:
        common.write(output / "state.json", {"status": "failed", "returncode": rc,
                                              "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        (output / "phase.txt").write_text("failed\n", encoding="utf-8")
        (output / "exit-state.tsv").write_text(f"failed\t{rc}\n", encoding="utf-8")
        raise SystemExit(rc)

    conversion = common.read(Path(plan["capture"]) / "conversion.json")
    checked = common.validate_replay(output, conversion, config)
    summary = common.read(output / "replay.json")["summary"]
    measured_mmu = summary["measurement"]["mmu"]
    flag = f"{args.case}_counterfactual"
    common.require(summary.get(flag) is True, "counterfactual activation flag missing")
    if args.case == "pim_perfect_pwc":
        common.require(measured_mmu["pim_perfect_pwc_walks"] > 0, "no measured PIM walks received perfect PWC hits")
    else:
        hit_key = f"{args.case}s"
        common.require(measured_mmu[hit_key] > 0, f"no measured leaf PTE received forced {CACHE_TIERS[args.case]} hit")
        common.require(measured_mmu["pte_references"] > measured_mmu[hit_key],
                       "upper page-table traffic was incorrectly removed")
    checked.update({
        "counterfactual": args.case,
        "activation_flag": flag,
        "pim_perfect_pwc_walks": measured_mmu["pim_perfect_pwc_walks"],
        "pim_leaf_pte_l1_hits": measured_mmu["pim_leaf_pte_l1_hits"],
        "pim_leaf_pte_l2_hits": measured_mmu["pim_leaf_pte_l2_hits"],
        "pim_leaf_pte_llc_hits": measured_mmu["pim_leaf_pte_llc_hits"],
        "replay_sha256": common.digest(output / "replay.json"),
    })
    common.write(output / "validation.json", checked)
    result = {
        "schema": "stage516-leaf-cache-latency-counterfactual-result-v1",
        "status": "passed",
        "case": args.case,
        "metrics": common.metrics(output),
        "measured_mmu": measured_mmu,
        "strict_numeric_passed": False,
        "formal_steady_state_claim": False,
    }
    common.write(output / "results.json", result)
    common.write(output / "state.json", {"status": "passed",
                                          "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    (output / "phase.txt").write_text("complete\n", encoding="utf-8")
    (output / "exit-state.tsv").write_text("complete\t0\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=sorted(CASES), required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--validation-root", type=Path, required=True)
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--address-space-gib", type=int, default=12)
    parser.add_argument("--timeout-seconds", type=int, default=36 * 3600)
    main(parser.parse_args())
