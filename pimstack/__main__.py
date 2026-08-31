"""Command-line entry point: ``python -m pimstack ...``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .model import AddressMode, GemvProblem, HardwareContext, PagePolicy, Schedule
from .plan import compile_plan
from .prefetch import make_prefetcher
from .runtime import PIMRuntime, allocate_runtime_buffers, dense_reference_from_packed
from .simulator import TranslationSimulator
from .trace import read_trace, write_trace


def _enum_choices(enum_type) -> list[str]:
    return [item.value for item in enum_type]


def generate_trace(args: argparse.Namespace) -> Path:
    problem = GemvProblem(args.m, args.k, alpha=1.0, beta=args.beta)
    hardware = HardwareContext(accumulator_slots=args.accumulator_slots)
    schedule = Schedule(args.schedule)
    plan = compile_plan(problem, hardware, schedule=schedule, bos_group=args.bos_group)

    if args.check:
        rng = np.random.default_rng(args.seed)
        weights = rng.normal(0.0, 0.25, size=(args.m, args.k)).astype(np.float32)
        vector = rng.normal(0.0, 0.25, size=args.k).astype(np.float32)
        initial = rng.normal(0.0, 0.25, size=args.m).astype(np.float32) if args.beta else None
        buffers = allocate_runtime_buffers(
            problem,
            hardware,
            weights=weights,
            vector=vector,
            result=initial,
        )
        golden = dense_reference_from_packed(buffers)
    else:
        buffers = allocate_runtime_buffers(problem, hardware, trace_only=True)
        golden = None

    runtime = PIMRuntime(
        plan,
        buffers,
        page_policy=PagePolicy(args.page_policy),
        address_mode=AddressMode(args.address_mode),
        asid=args.asid,
    )
    if golden is not None:
        actual = runtime.execute_reference()
        if not np.array_equal(actual.view(np.uint32), golden.view(np.uint32)):
            max_error = float(np.max(np.abs(actual - golden)))
            raise RuntimeError(f"PIMPlan numerical check failed (max abs error={max_error})")

    output = Path(args.output)
    write_trace(runtime, output)
    manifest_path = output.with_suffix(".manifest.json")
    manifest = {
        **plan.manifest(),
        "trace": str(output),
        "page_policy": args.page_policy,
        "address_mode": args.address_mode,
        "numerically_checked": bool(args.check),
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
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                "trace": str(output),
                "manifest": str(manifest_path),
                "instructions": plan.instruction_count,
                "m_tiles": plan.m_tiles,
                "k_tiles": plan.k_tiles,
                "native_mac_waves_per_instruction": hardware.native_mac_waves,
                "checked": bool(args.check),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return output


def simulate_trace(args: argparse.Namespace) -> list[dict]:
    trace = read_trace(args.trace)
    simulator = TranslationSimulator(
        trace,
        tlb_entries=args.tlb_entries,
        walk_latency=args.walk_latency,
        issue_gap=args.issue_gap,
    )
    names = [name.strip() for name in args.prefetchers.split(",") if name.strip()]
    results = [
        simulator.run(make_prefetcher(name, distance=args.distance)).to_json() for name in names
    ]
    print(
        "prefetcher      cycles       stall     hit%   accuracy coverage timely unused"
    )
    for item in results:
        hit_rate = item["tlb_hits"] / item["demand_requests"] if item["demand_requests"] else 0.0
        print(
            f"{item['prefetcher']:<15} {item['cycles']:>9} {item['translation_stall_cycles']:>11} "
            f"{hit_rate:>7.1%} {item['accuracy']:>8.1%} {item['coverage']:>8.1%} "
            f"{item['timely_fraction']:>7.1%} {item['unused_prefetches']:>6}"
        )
    if args.metrics:
        output = Path(args.metrics)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def _add_generate_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--m", type=int, required=True)
    parser.add_argument("--k", type=int, required=True)
    parser.add_argument("--schedule", choices=_enum_choices(Schedule), default="bos")
    parser.add_argument("--bos-group", type=int, default=4)
    parser.add_argument("--accumulator-slots", type=int, default=4)
    parser.add_argument("--beta", type=float, choices=(0.0, 1.0), default=0.0)
    parser.add_argument("--page-policy", choices=_enum_choices(PagePolicy), default="4k")
    parser.add_argument("--address-mode", choices=_enum_choices(AddressMode), default="replay")
    parser.add_argument("--asid", type=int, default=1)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--check", action="store_true", help="materialize random data and check BF16 result")
    parser.add_argument("--output", required=True)


def _add_simulate_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("trace")
    parser.add_argument(
        "--prefetchers",
        default="demand,next-page,stride,pim-window",
        help="comma-separated: demand,next-page,stride,pim-window",
    )
    parser.add_argument("--distance", type=int, default=8)
    parser.add_argument("--tlb-entries", type=int, default=64)
    parser.add_argument("--walk-latency", type=int, default=120)
    parser.add_argument("--issue-gap", type=int, default=8)
    parser.add_argument("--metrics")


def main() -> None:
    parser = argparse.ArgumentParser(description="AiM-style PIM GEMV research stack")
    sub = parser.add_subparsers(dest="command", required=True)
    generate = sub.add_parser("generate", help="lower GEMV and emit a runtime-VA trace")
    _add_generate_arguments(generate)
    generate.set_defaults(func=lambda args: generate_trace(args))

    simulate = sub.add_parser("simulate", help="evaluate translation prefetchers")
    _add_simulate_arguments(simulate)
    simulate.set_defaults(func=lambda args: simulate_trace(args))

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
