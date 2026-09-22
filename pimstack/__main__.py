"""Command-line entry point: ``python -m pimstack ...``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .model import AddressMode, PagePolicy, TileOrder
from .pipeline import generate_trace_bundle, generate_trace_suite, load_json


def _enum_choices(enum_type) -> list[str]:
    return [item.value for item in enum_type]


def generate_trace(args: argparse.Namespace) -> Path:
    if args.tile_order != TileOrder.K_BLOCKED_M_MAJOR.value:
        raise ValueError("only the validated K-blocked M-major lowering is supported")
    mmu_profile = load_json(args.mmu_profile) if args.mmu_profile else None
    bundle = generate_trace_bundle(
        m=args.m,
        k=args.k,
        beta=args.beta,
        output=args.output,
        page_policy=PagePolicy(args.page_policy),
        address_mode=AddressMode(args.address_mode),
        asid=args.asid,
        seed=args.seed,
        check=args.check,
        mmu_profile=mmu_profile,
        pacc_registers=args.pacc_registers,
    )
    print(
        json.dumps(
            {
                "trace": str(bundle.trace),
                "assembly": str(bundle.assembly),
                "pc_map_csv": str(bundle.pc_map_csv),
                "accesses_csv": str(bundle.accesses_csv),
                "explanation": str(bundle.explanation),
                "manifest": str(bundle.manifest),
                "pim_instructions": bundle.metadata["instruction_count"],
                "compute_slice_instructions": bundle.metadata[
                    "architectural_instruction_count"
                ],
                "m_tiles": bundle.metadata["m_tiles"],
                "k_tiles": bundle.metadata["k_tiles"],
                "checked": bundle.metadata["numerically_checked"],
                "matrix_layout": bundle.metadata["matrix_layout"],
                "accumulator_pairs": bundle.metadata["accumulator_pairs"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return bundle.trace


def generate_suite(args: argparse.Namespace) -> dict:
    result = generate_trace_suite(args.config)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return result


def _add_generate_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--m", type=int, required=True)
    parser.add_argument("--k", type=int, required=True)
    parser.add_argument(
        "--tile-order",
        choices=_enum_choices(TileOrder),
        default=TileOrder.K_BLOCKED_M_MAJOR.value,
    )
    parser.add_argument(
        "--accumulator-pairs", "--pacc-registers",
        dest="pacc_registers",
        type=int,
        default=4,
        help="logical FP32 blocks, each in two ZMMs (1..15); --pacc-registers is a compatibility alias",
    )
    parser.add_argument("--beta", type=float, choices=(0.0, 1.0), default=0.0)
    parser.add_argument("--page-policy", choices=_enum_choices(PagePolicy), default="4k")
    parser.add_argument("--address-mode", choices=_enum_choices(AddressMode), default="replay")
    parser.add_argument("--asid", type=int, default=1)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--check", action="store_true", help="materialize random data and check BF16 result")
    parser.add_argument("--mmu-profile", help="JSON file copied into the trace manifest")
    parser.add_argument("--output", required=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="AiM-style PIM GEMV research stack")
    sub = parser.add_subparsers(dest="command", required=True)
    generate = sub.add_parser("generate", help="lower GEMV and emit a runtime-VA trace")
    _add_generate_arguments(generate)
    generate.set_defaults(func=lambda args: generate_trace(args))

    suite = sub.add_parser("suite", help="generate traces for every shape/page policy in a JSON config")
    suite.add_argument("--config", required=True)
    suite.set_defaults(func=lambda args: generate_suite(args))

    validate = sub.add_parser("validate", help="independently validate v8 ZMM/VA/page contracts")
    validate.add_argument("--trace", required=True)
    def run_validate(args):
        from .validation import validate_trace
        print(json.dumps(validate_trace(args.trace), indent=2))
    validate.set_defaults(func=run_validate)

    mixed = sub.add_parser(
        "mix-trace",
        help="replace marker-filtered CPU reference GEMV regions with PIM instructions",
    )
    mixed.add_argument("--cpu-trace", required=True, help="uncompressed 64-byte ChampSim input_instr stream")
    mixed.add_argument("--markers", required=True, help="pim_mix_tracer JSONL sidecar")
    mixed.add_argument("--output", help="pim-mixed-trace-v9 JSONL output")
    mixed.add_argument(
        "--scan-only",
        action="store_true",
        help="validate/count the trace without writing multi-GB JSONL",
    )
    def run_mix_trace(args):
        from .mixed_trace import scan_mixed_trace, write_mixed_trace
        if args.scan_only:
            result = scan_mixed_trace(args.cpu_trace, args.markers)
        else:
            if not args.output:
                parser.error("mix-trace requires --output unless --scan-only is used")
            result = write_mixed_trace(args.cpu_trace, args.markers, args.output)
        print(json.dumps(result, indent=2))
    mixed.set_defaults(func=run_mix_trace)

    experiment = sub.add_parser("experiment", help="run one implemented stage and generate its acceptance report")
    experiment.add_argument("--stage", type=int, choices=[1, 2, 3, 35, 4, 53, 54, 55, 56, 57], required=True,
                            help="implemented gate; use 35 for Stage 3.5 and 53..57 for Stages 5.3..5.7")
    experiment.add_argument("--output")
    experiment.add_argument("--artifacts")
    experiment.add_argument("--champsim-root", help="stage 2: pinned isolated ChampSim worktree")
    experiment.add_argument("--mmu-profile", help="stage 2: explicit v2 MMU profile")
    experiment.add_argument("--champsim-deps", help="stage 3: vcpkg_installed/x64-linux prefix")
    experiment.add_argument("--pipeline-profile", help="stage 3: core/PIM isolation JSON")
    experiment.add_argument("--mixed-trace", help="stage 5.3: real pim-mixed-trace-v9 JSONL")
    experiment.add_argument("--workers", type=int, default=1,
                            help="stage 5.3: independent full-trace cases to run concurrently")
    experiment.add_argument("--resume", action="store_true",
                            help="stage 5.3: reuse validated audit files whose timing inputs match")
    def run_experiment(args):
        stage_label = {35: "3.5", 53: "5.3", 54: "5.4", 55: "5.5", 56: "5.6", 57: "5.7"}.get(args.stage, str(args.stage))
        output = args.output or f"reports/stage{stage_label}"
        artifacts = args.artifacts or f"artifacts/stage{stage_label}"
        if args.stage == 1:
            from .experiments import stage1
            result = stage1(output, artifacts)
        else:
            if not args.champsim_root:
                parser.error("stages 2/3/3.5/4/5.3 require --champsim-root")
            if args.stage == 2:
                from .mmu_stage2 import stage2
                result = stage2(output, artifacts, args.champsim_root, args.mmu_profile)
            elif args.stage == 3:
                if not args.champsim_deps:
                    parser.error("stage 3 requires --champsim-deps")
                from .ooo_stage3 import stage3
                result = stage3(output, artifacts, args.champsim_root, args.champsim_deps, args.pipeline_profile)
            elif args.stage == 35:
                if not args.champsim_deps:
                    parser.error("stage 3.5 requires --champsim-deps")
                from .memory_stage35 import stage35
                result = stage35(output, artifacts, args.champsim_root, args.champsim_deps, args.pipeline_profile)
            elif args.stage == 4:
                if not args.champsim_deps:
                    parser.error("stage 4 requires --champsim-deps")
                from .prefetch_stage4 import stage4
                result = stage4(output, artifacts, args.champsim_root, args.champsim_deps, args.pipeline_profile)
            elif args.stage == 53:
                if not args.champsim_deps or not args.mixed_trace:
                    parser.error("stage 5.3 requires --champsim-deps and --mixed-trace")
                from .stage5_bottleneck import stage53
                result = stage53(output, artifacts, args.champsim_root, args.champsim_deps,
                                 args.mixed_trace, args.pipeline_profile, args.workers, args.resume)
            elif args.stage == 54:
                if not args.champsim_deps or not args.mixed_trace:
                    parser.error("stage 5.4 requires --champsim-deps and --mixed-trace")
                from .stage5_stride_prefetch import stage54
                result = stage54(output, artifacts, args.champsim_root, args.champsim_deps,
                                 args.mixed_trace, args.pipeline_profile, args.workers, args.resume)
            elif args.stage == 55:
                if not args.champsim_deps or not args.mixed_trace:
                    parser.error("stage 5.5 requires --champsim-deps and --mixed-trace")
                from .stage5_atp_sbfp import stage55
                result = stage55(output, artifacts, args.champsim_root, args.champsim_deps,
                                 args.mixed_trace, args.pipeline_profile, args.workers, args.resume)
            elif args.stage == 56:
                if not args.champsim_deps or not args.mixed_trace:
                    parser.error("stage 5.6 requires --champsim-deps and --mixed-trace")
                from .stage5_pim_base_prefetch import stage56
                result = stage56(output, artifacts, args.champsim_root, args.champsim_deps,
                                 args.mixed_trace, args.pipeline_profile, args.workers, args.resume)
            else:
                if not args.champsim_deps or not args.mixed_trace:
                    parser.error("stage 5.7 requires --champsim-deps and --mixed-trace")
                from .stage5_pim_sibling_filter import stage57
                result = stage57(output, artifacts, args.champsim_root, args.champsim_deps,
                                 args.mixed_trace, args.pipeline_profile, args.workers, args.resume)
        print(json.dumps(result, indent=2))
    experiment.set_defaults(func=run_experiment)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
