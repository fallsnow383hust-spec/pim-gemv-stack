#!/usr/bin/env python3
"""Generate PIM GEMV traces and sweep translation-prefetch policies.

The runner deliberately keeps trace generation separate from simulation.  A
trace is generated once for each workload/schedule/page-policy tuple and then
reused across every MMU and prefetcher configuration.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pimstack.model import AddressMode, GemvProblem, HardwareContext, PagePolicy, Schedule
from pimstack.plan import compile_plan
from pimstack.prefetch import make_prefetcher
from pimstack.runtime import PIMRuntime, allocate_runtime_buffers
from pimstack.simulator import TranslationSimulator
from pimstack.trace import read_trace, write_trace


QUICK_CONFIG: dict[str, Any] = {
    "output_dir": "artifacts/server_runs/quick",
    "workloads": [{"name": "smoke", "m": 96, "k": 160}],
    "schedules": ["bos"],
    "page_policies": ["4k"],
    "bos_group": 4,
    "accumulator_slots": 4,
    "prefetchers": ["demand", "next-page", "stride", "pim-window"],
    "distances": [1, 2, 4, 8],
    "mmu": {"tlb_entries": [64], "walk_latency": [120], "issue_gap": [8]},
    "selection": {"min_accuracy": 0.5, "max_unused_rate": 0.5},
}


def _csv_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return value


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: _csv_value(row.get(key, "")) for key in fields} for row in rows)


def _slug(text: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in "-_" else "-" for char in text)
    return cleaned.strip("-") or "workload"


def _validate_list(config: dict[str, Any], key: str) -> list[Any]:
    values = config.get(key)
    if not isinstance(values, list) or not values:
        raise ValueError(f"{key} must be a non-empty list")
    return values


def validate_config(config: dict[str, Any]) -> None:
    workloads = _validate_list(config, "workloads")
    _validate_list(config, "schedules")
    _validate_list(config, "page_policies")
    _validate_list(config, "prefetchers")
    distances = _validate_list(config, "distances")
    for workload in workloads:
        if not isinstance(workload, dict) or int(workload.get("m", 0)) <= 0 or int(workload.get("k", 0)) <= 0:
            raise ValueError("each workload needs positive m and k")
    if any(int(distance) < 0 for distance in distances):
        raise ValueError("prefetch distances must be non-negative")
    mmu = config.get("mmu", {})
    for key in ("tlb_entries", "walk_latency", "issue_gap"):
        values = mmu.get(key)
        if not isinstance(values, list) or not values:
            raise ValueError(f"mmu.{key} must be a non-empty list")


def _trace_manifest(runtime: PIMRuntime, trace_path: Path) -> dict[str, Any]:
    return {
        **runtime.plan.manifest(),
        "trace": str(trace_path),
        "page_policy": runtime.page_policy.value,
        "address_mode": runtime.address_mode.value,
        "numerically_checked": False,
        "allocations": {
            name: {
                "va": allocation.va,
                "va_hex": hex(allocation.va),
                "host_va": allocation.host_va,
                "host_va_hex": hex(allocation.host_va),
                "length": allocation.length,
            }
            for name, allocation in runtime.allocations.items()
        },
    }


def ensure_trace(
    trace_path: Path,
    workload: dict[str, Any],
    schedule_name: str,
    page_policy_name: str,
    config: dict[str, Any],
    *,
    force: bool,
) -> Path:
    if trace_path.exists() and not force:
        print(f"[reuse] {trace_path}", flush=True)
        return trace_path

    problem = GemvProblem(int(workload["m"]), int(workload["k"]), beta=float(workload.get("beta", 0.0)))
    hardware = HardwareContext(accumulator_slots=int(config.get("accumulator_slots", 4)))
    plan = compile_plan(
        problem,
        hardware,
        schedule=Schedule(schedule_name),
        bos_group=int(config.get("bos_group", 4)),
    )
    buffers = allocate_runtime_buffers(problem, hardware, trace_only=True)
    runtime = PIMRuntime(
        plan,
        buffers,
        page_policy=PagePolicy(page_policy_name),
        address_mode=AddressMode.REPLAY,
        asid=int(config.get("asid", 1)),
    )
    print(
        f"[trace] {workload['name']} M={problem.m} K={problem.k} "
        f"schedule={schedule_name} pages={page_policy_name} ops={plan.instruction_count}",
        flush=True,
    )
    write_trace(runtime, trace_path)
    manifest_path = trace_path.with_suffix(".manifest.json")
    manifest_path.write_text(
        json.dumps(_trace_manifest(runtime, trace_path), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return trace_path


def _policy_points(prefetchers: Iterable[str], distances: Iterable[int]) -> Iterable[tuple[str, int | None]]:
    for name in prefetchers:
        if name == "pim-window":
            for distance in distances:
                yield name, int(distance)
        else:
            yield name, None


def _scenario_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        row["workload"],
        row["schedule"],
        row["page_policy"],
        row["tlb_entries"],
        row["walk_latency"],
        row["issue_gap"],
    )


def add_derived_metrics(rows: list[dict[str, Any]]) -> None:
    baselines = {_scenario_key(row): row for row in rows if row["prefetcher"] == "demand"}
    for row in rows:
        baseline = baselines[_scenario_key(row)]
        row["cycle_speedup"] = baseline["cycles"] / row["cycles"] if row["cycles"] else 0.0
        baseline_stall = baseline["translation_stall_cycles"]
        row["stall_reduction"] = (
            1.0 - row["translation_stall_cycles"] / baseline_stall if baseline_stall else 0.0
        )
        issued = row["prefetches_issued"]
        row["unused_rate"] = row["unused_prefetches"] / issued if issued else 0.0
        row["prefetches_per_demand"] = (
            issued / row["demand_requests"] if row["demand_requests"] else 0.0
        )


def choose_recommendations(
    rows: list[dict[str, Any]], *, min_accuracy: float, max_unused_rate: float
) -> list[dict[str, Any]]:
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[_scenario_key(row)].append(row)

    recommendations: list[dict[str, Any]] = []
    for key, candidates in grouped.items():
        baseline = next(row for row in candidates if row["prefetcher"] == "demand")
        safe = [
            row
            for row in candidates
            if row["prefetcher"] != "demand"
            and row["cycles"] < baseline["cycles"]
            and row["accuracy"] >= min_accuracy
            and row["unused_rate"] <= max_unused_rate
        ]
        if safe:
            winner = min(
                safe,
                key=lambda row: (
                    row["cycles"],
                    row["prefetches_issued"],
                    row["distance"] if row["distance"] is not None else -1,
                ),
            )
            reason = "lowest cycles among policies meeting accuracy/unused guardrails"
        else:
            winner = baseline
            reason = "demand baseline: no prefetch policy improved cycles within guardrails"
        recommendations.append(
            {
                "workload": key[0],
                "schedule": key[1],
                "page_policy": key[2],
                "tlb_entries": key[3],
                "walk_latency": key[4],
                "issue_gap": key[5],
                "recommended_prefetcher": winner["prefetcher"],
                "recommended_distance": winner["distance"],
                "cycle_speedup": winner["cycle_speedup"],
                "stall_reduction": winner["stall_reduction"],
                "accuracy": winner["accuracy"],
                "coverage": winner["coverage"],
                "unused_rate": winner["unused_rate"],
                "reason": reason,
            }
        )
    return recommendations


def aggregate_policies(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, int | None], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(row["prefetcher"], row["distance"])].append(row)
    output: list[dict[str, Any]] = []
    for (prefetcher, distance), candidates in grouped.items():
        speedups = [max(float(row["cycle_speedup"]), 1e-12) for row in candidates]
        output.append(
            {
                "prefetcher": prefetcher,
                "distance": distance,
                "scenarios": len(candidates),
                "geomean_cycle_speedup": math.exp(mean(math.log(value) for value in speedups)),
                "mean_stall_reduction": mean(float(row["stall_reduction"]) for row in candidates),
                "mean_accuracy": mean(float(row["accuracy"]) for row in candidates),
                "mean_coverage": mean(float(row["coverage"]) for row in candidates),
                "mean_unused_rate": mean(float(row["unused_rate"]) for row in candidates),
            }
        )
    return sorted(output, key=lambda row: row["geomean_cycle_speedup"], reverse=True)


def run(config: dict[str, Any], *, force_traces: bool) -> Path:
    validate_config(config)
    root = Path(config["output_dir"])
    trace_dir = root / "traces"
    root.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    mmu = config["mmu"]
    policies = list(_policy_points(config["prefetchers"], config["distances"]))
    for workload in config["workloads"]:
        workload_name = _slug(str(workload.get("name", f"m{workload['m']}_k{workload['k']}")))
        for schedule in config["schedules"]:
            for page_policy in config["page_policies"]:
                trace_path = trace_dir / f"{workload_name}.{schedule}.{page_policy}.jsonl"
                ensure_trace(
                    trace_path,
                    workload,
                    str(schedule),
                    str(page_policy),
                    config,
                    force=force_traces,
                )
                trace = read_trace(trace_path)
                for tlb_entries in mmu["tlb_entries"]:
                    for walk_latency in mmu["walk_latency"]:
                        for issue_gap in mmu["issue_gap"]:
                            simulator = TranslationSimulator(
                                trace,
                                tlb_entries=int(tlb_entries),
                                walk_latency=int(walk_latency),
                                issue_gap=int(issue_gap),
                            )
                            for prefetcher_name, distance in policies:
                                predictor = make_prefetcher(
                                    prefetcher_name,
                                    distance=int(distance or 0),
                                )
                                metrics = simulator.run(predictor).to_json()
                                rows.append(
                                    {
                                        "workload": workload_name,
                                        "m": int(workload["m"]),
                                        "k": int(workload["k"]),
                                        "schedule": str(schedule),
                                        "page_policy": str(page_policy),
                                        "trace": str(trace_path),
                                        "tlb_entries": int(tlb_entries),
                                        "walk_latency": int(walk_latency),
                                        "issue_gap": int(issue_gap),
                                        "distance": distance,
                                        **metrics,
                                    }
                                )
                            print(
                                f"[simulate] {workload_name} {schedule}/{page_policy} "
                                f"TLB={tlb_entries} walk={walk_latency} gap={issue_gap}",
                                flush=True,
                            )

    add_derived_metrics(rows)
    selection = config.get("selection", {})
    recommendations = choose_recommendations(
        rows,
        min_accuracy=float(selection.get("min_accuracy", 0.5)),
        max_unused_rate=float(selection.get("max_unused_rate", 0.5)),
    )
    aggregate = aggregate_policies(rows)

    (root / "raw_results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    _write_csv(root / "raw_results.csv", rows)
    _write_csv(root / "recommendations.csv", recommendations)
    _write_csv(root / "aggregate.csv", aggregate)
    resolved = dict(config)
    resolved["python"] = sys.version
    (root / "resolved_config.json").write_text(json.dumps(resolved, indent=2), encoding="utf-8")

    print("\nRecommended policies:")
    for item in recommendations:
        distance = "-" if item["recommended_distance"] is None else item["recommended_distance"]
        print(
            f"  {item['workload']} {item['schedule']}/{item['page_policy']}: "
            f"{item['recommended_prefetcher']} distance={distance} "
            f"speedup={item['cycle_speedup']:.3f} accuracy={item['accuracy']:.1%} "
            f"coverage={item['coverage']:.1%} unused={item['unused_rate']:.1%}"
        )
    print(f"\nResults: {root.resolve()}")
    return root


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--config", type=Path, help="JSON experiment configuration")
    source.add_argument("--quick", action="store_true", help="run a small end-to-end smoke sweep")
    parser.add_argument("--force-traces", action="store_true", help="regenerate traces that already exist")
    args = parser.parse_args()

    if args.quick:
        config = QUICK_CONFIG
    else:
        config = json.loads(args.config.read_text(encoding="utf-8"))
    run(config, force_traces=args.force_traces)


if __name__ == "__main__":
    main()
