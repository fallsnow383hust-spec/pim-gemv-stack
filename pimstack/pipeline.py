"""End-to-end trace bundle generation used by the CLI and server suite."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .assembly import write_assembly
from .model import (
    AddressMode,
    GemvProblem,
    HardwareContext,
    PagePolicy,
    TileOrder,
)
from .plan import compile_plan
from .report import write_access_csv, write_analysis, write_pc_map_csv
from .runtime import PIMRuntime, allocate_runtime_buffers, dense_reference_from_storage
from .trace import write_trace
from .isa import execute_instruction_reference


@dataclass(frozen=True)
class TraceBundle:
    trace: Path
    assembly: Path
    pc_map_csv: Path
    accesses_csv: Path
    explanation: Path
    manifest: Path
    metadata: dict


def _companion_path(trace_path: Path, suffix: str) -> Path:
    stem = trace_path.with_suffix("")
    return stem.with_suffix(suffix)


def generate_trace_bundle(
    *,
    m: int,
    k: int,
    output: str | Path,
    beta: float = 0.0,
    page_policy: PagePolicy = PagePolicy.BASE_4K,
    address_mode: AddressMode = AddressMode.REPLAY,
    asid: int = 1,
    seed: int = 7,
    check: bool = False,
    mmu_profile: dict | None = None,
    pacc_registers: int = 4,
) -> TraceBundle:
    problem = GemvProblem(m, k, alpha=1.0, beta=beta)
    hardware = HardwareContext(pacc_registers=pacc_registers)
    plan = compile_plan(
        problem, hardware, tile_order=TileOrder.K_BLOCKED_M_MAJOR
    )

    if check:
        rng = np.random.default_rng(seed)
        matrix = rng.normal(0.0, 0.25, size=(m, k)).astype(np.float32)
        vector = rng.normal(0.0, 0.25, size=m).astype(np.float32)
        initial = rng.normal(0.0, 0.25, size=k).astype(np.float32) if beta else None
        buffers = allocate_runtime_buffers(
            problem,
            hardware,
            matrix=matrix,
            vector=vector,
            result=initial,
        )
        golden = dense_reference_from_storage(buffers)
    else:
        buffers = allocate_runtime_buffers(problem, hardware, trace_only=True)
        golden = None

    runtime = PIMRuntime(
        plan,
        buffers,
        page_policy=page_policy,
        address_mode=address_mode,
        asid=asid,
    )
    if golden is not None:
        actual = execute_instruction_reference(runtime)
        if not np.array_equal(actual.view(np.uint32), golden.view(np.uint32)):
            max_error = float(np.max(np.abs(actual - golden)))
            raise RuntimeError(f"PIMPlan numerical check failed (max abs error={max_error})")

    trace_path = Path(output)
    assembly_path = _companion_path(trace_path, ".pim.s")
    pc_map_path = _companion_path(trace_path, ".pcmap.csv")
    access_path = _companion_path(trace_path, ".accesses.csv")
    explanation_path = _companion_path(trace_path, ".explain.json")
    manifest_path = _companion_path(trace_path, ".manifest.json")
    write_trace(runtime, trace_path)
    if check:
        from .validation import validate_trace
        validate_trace(trace_path)
    write_assembly(runtime, assembly_path)
    write_pc_map_csv(runtime, pc_map_path)
    write_access_csv(runtime, access_path)
    write_analysis(runtime, explanation_path)

    metadata = {
        **plan.manifest(),
        "files": {
            "trace": str(trace_path),
            "assembly": str(assembly_path),
            "pc_map_csv": str(pc_map_path),
            "accesses_csv": str(access_path),
            "explanation": str(explanation_path),
        },
        "page_policy": page_policy.value,
        "address_mode": address_mode.value,
        "matrix_layout": hardware.matrix_layout.value,
        "accumulator_pairs": hardware.pacc_registers,
        "pacc_registers": hardware.pacc_registers,
        "pacc_registers_note": "deprecated compatibility key; counts logical ZMM pairs, not new architectural registers",
        "numerically_checked": check,
        "structurally_checked": check,
        "mmu_profile": mmu_profile,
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
    manifest_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return TraceBundle(
        trace=trace_path,
        assembly=assembly_path,
        pc_map_csv=pc_map_path,
        accesses_csv=access_path,
        explanation=explanation_path,
        manifest=manifest_path,
        metadata=metadata,
    )


def load_json(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object in {path}")
    return value


def generate_trace_suite(config_path: str | Path) -> dict:
    config_file = Path(config_path)
    config = load_json(config_file)
    workloads = config.get("workloads")
    policies = config.get("page_policies", ["4k"])
    if not isinstance(workloads, list) or not workloads:
        raise ValueError("trace suite requires a non-empty workloads list")
    if not isinstance(policies, list) or not policies:
        raise ValueError("trace suite requires a non-empty page_policies list")
    if "weight_layouts" in config or "matrix_layouts" in config:
        raise ValueError(
            "matrix layout is fixed to column-major in this artifact"
        )

    output_dir = Path(config.get("output_dir", "artifacts/trace_suite"))
    mmu_profile = None
    mmu_path = config.get("mmu_profile")
    if mmu_path:
        candidate = Path(mmu_path)
        if not candidate.is_absolute():
            candidate = config_file.parent / candidate
        mmu_profile = load_json(candidate)

    address_mode = AddressMode(config.get("address_mode", "replay"))
    pacc_registers = int(config.get("accumulator_pairs", config.get("pacc_registers", 4)))
    bundles: list[dict] = []
    for workload in workloads:
        name = str(workload["name"])
        m = int(workload["m"])
        k = int(workload["k"])
        beta = float(workload.get("beta", 0.0))
        for policy_name in policies:
            policy = PagePolicy(policy_name)
            trace_path = output_dir / (
                f"{name}_m{m}_k{k}_column_major_r{pacc_registers}_{policy.value}.jsonl"
            )
            bundle = generate_trace_bundle(
                m=m,
                k=k,
                beta=beta,
                output=trace_path,
                page_policy=policy,
                address_mode=address_mode,
                asid=int(config.get("asid", 1)),
                seed=int(config.get("seed", 7)),
                check=bool(config.get("check", False)),
                mmu_profile=mmu_profile,
                pacc_registers=pacc_registers,
            )
            bundles.append(
                {
                    "name": name,
                    "m": m,
                    "k": k,
                    "matrix_layout": "column-major",
                    "accumulator_pairs": pacc_registers,
                    "page_policy": policy.value,
                    "files": bundle.metadata["files"],
                    "manifest": str(bundle.manifest),
                    "pim_instructions": bundle.metadata["instruction_count"],
                    "compute_slice_instructions": bundle.metadata[
                        "architectural_instruction_count"
                    ],
                }
            )

    suite_manifest = {
        "schema": "pim-gemv-trace-suite-v5",
        "config": str(config_file),
        "address_mode": address_mode.value,
        "matrix_layout": "column-major",
        "pacc_registers": pacc_registers,
        "accumulator_pairs": pacc_registers,
        "mmu_profile": mmu_profile,
        "bundles": bundles,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "suite_manifest.json"
    manifest_path.write_text(
        json.dumps(suite_manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {**suite_manifest, "manifest": str(manifest_path)}
