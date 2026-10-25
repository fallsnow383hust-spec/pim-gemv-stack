#!/usr/bin/env python3
"""Validate Stage 5.16 leaf-PTE cache-latency counterfactuals."""

from __future__ import annotations

import argparse
import copy
import json
import subprocess
from pathlib import Path


def read(path: Path):
    with path.open(encoding="utf-8") as source:
        return json.load(source)


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as target:
        json.dump(value, target, indent=2, sort_keys=True)
        target.write("\n")


def run(binary: Path, config: Path, mmu: Path, trace: Path, output: Path) -> dict:
    log = output.with_suffix(".log")
    with log.open("w", encoding="utf-8") as stream:
        subprocess.run(
            [str(binary), str(config), str(mmu), str(trace), str(output)],
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )
    return read(output)


def legacy_view(result: dict) -> dict:
    value = copy.deepcopy(result)
    summary = value["summary"]
    for field in ("pim_leaf_pte_l2_hit_latency", "pim_leaf_pte_llc_hit_latency"):
        summary["mmu_config"].pop(field, None)
    for mmu in (summary["mmu"], summary["measurement"]["mmu"]):
        mmu.pop("pim_leaf_pte_l2_hits", None)
        mmu.pop("pim_leaf_pte_llc_hits", None)
    return value


def main(args) -> None:
    args.output.mkdir(parents=True, exist_ok=False)
    policy_output = args.output / "policy-equality"
    policy_output.mkdir()
    comparisons = []
    for config in sorted(args.reference_policy_dir.glob("*.config.json")):
        name = config.name.removesuffix(".config.json")
        old_path = args.reference_policy_dir / f"{name}.new.json"
        if not old_path.is_file():
            continue
        new_path = policy_output / f"{name}.new.json"
        new = run(args.new_binary, config, args.mmu, args.trace, new_path)
        equal = legacy_view(new) == read(old_path)
        comparisons.append({"case": name, "equal": equal})
        if not equal:
            raise RuntimeError(f"legacy output changed for {name}")
    if not comparisons:
        raise RuntimeError("no reference policies were compared")
    write(policy_output / "validation.json", {
        "status": "passed",
        "comparison": "all legacy JSON fields exactly equal after removing the two new zero counters and latency labels",
        "cases": comparisons,
    })
    write(args.output / "micro-equality.json", {
        "passed": True,
        "comparison": f"{len(comparisons)} pre-existing policies exactly equal when new controls are disabled",
    })

    probe_output = args.output / "counterfactual-probe"
    probe_output.mkdir()
    baseline = read(args.reference_policy_dir / "none.config.json")
    probes = []
    for case, tier in (("pim_leaf_pte_l2_hit", "l2"), ("pim_leaf_pte_llc_hit", "llc")):
        config = copy.deepcopy(baseline)
        config["pim"][case] = True
        latency = config["memory_hierarchy"][tier]["hit_latency"]
        config["pim"][f"{case}_latency"] = latency
        config_path = probe_output / f"{case}.config.json"
        result_path = probe_output / f"{case}.json"
        write(config_path, config)
        result = run(args.new_binary, config_path, args.mmu, args.trace, result_path)
        summary = result["summary"]
        measurement = summary["measurement"]["mmu"]
        hit_key = f"{case}s"
        hits = measurement[hit_key]
        if summary.get(f"{case}_counterfactual") is not True or hits <= 0:
            raise RuntimeError(f"{case} did not activate")
        if measurement["pte_references"] <= hits:
            raise RuntimeError(f"{case} incorrectly removed upper-level PTE traffic")
        for other in ("pim_leaf_pte_l1_hits", "pim_leaf_pte_l2_hits", "pim_leaf_pte_llc_hits"):
            if other != hit_key and measurement[other] != 0:
                raise RuntimeError(f"{case} leaked attribution into {other}")
        probes.append({
            "case": case,
            "tier": tier,
            "configured_hit_latency": latency,
            "measurement_hits": hits,
            "measurement_pte_references": measurement["pte_references"],
            "measurement_cycles": summary["measurement"]["cycles"],
        })
    if probes[0]["measurement_cycles"] > probes[1]["measurement_cycles"]:
        raise RuntimeError("L2 probe is slower than LLC probe")
    write(probe_output / "validation.json", {
        "status": "passed",
        "semantics": "PIM L1-TLB and STLB miss retains PTW queue, walker, and upper-level PTE traffic; only leaf service uses the selected fixed cache-hit latency",
        "probes": probes,
    })
    (args.output / "status.txt").write_text("validated\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-binary", type=Path, required=True)
    parser.add_argument("--mmu", type=Path, required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--reference-policy-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
