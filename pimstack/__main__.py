"""Command-line entry point: ``python -m pimstack ...``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .model import AddressMode, PagePolicy, TileOrder, WeightLayout
from .pipeline import generate_trace_bundle, generate_trace_suite, load_json


def _enum_choices(enum_type) -> list[str]:
    return [item.value for item in enum_type]


def generate_trace(args: argparse.Namespace) -> Path:
    if args.tile_order != TileOrder.M_MAJOR.value:
        raise ValueError("only the validated m-major lowering is supported")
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
        weight_layout=WeightLayout(args.weight_layout),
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
                "architectural_instructions": bundle.metadata[
                    "architectural_instruction_count"
                ],
                "m_tiles": bundle.metadata["m_tiles"],
                "k_tiles": bundle.metadata["k_tiles"],
                "checked": bundle.metadata["numerically_checked"],
                "weight_layout": bundle.metadata["weight_layout"],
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
    parser.add_argument("--tile-order", choices=_enum_choices(TileOrder), default="m-major")
    parser.add_argument(
        "--weight-layout", choices=_enum_choices(WeightLayout), default="packed"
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

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
