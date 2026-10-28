"""Recompute metadata-only capacity estimates. No arrays, network or workloads."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GIB = 1 << 30
MIB = 1 << 20
inputs_path = HERE / "inputs.json"
inputs = json.loads(inputs_path.read_text(encoding="utf-8"))

weights = []
for billions in inputs["parameter_counts_billions_nominal"]:
    byte_count = billions * 10**9 * 2
    weights.append({
        "nominal_parameters_billions": billions,
        "bf16_weight_bytes": byte_count,
        "bf16_weight_gib": byte_count / GIB,
        "4k_pages_if_contiguous_aligned": (byte_count + 4095) // 4096,
    })

matrices = []
for m, n in inputs["dense_matrix_shapes"]:
    matrices.append({
        "M": m, "N": n, "elements": m * n,
        "bf16_gib": m * n * 2 / GIB,
        "fp32_gib": m * n * 4 / GIB,
        "fp64_gib": m * n * 8 / GIB,
        "bf16_4k_pages_if_contiguous_aligned": (m * n * 2 + 4095) // 4096,
        "full_gemv_pim_tiles": ((m + 31) // 32) * ((n + 31) // 32),
    })

ffn = []
for model in inputs["model_configs"]:
    m, n = model["input_dim"], model["ffn_dim"]
    b = m * n * 2
    ffn.append({
        "model": model["model"], "layers": model["layers"],
        "A_shape_for_one_up_or_gate_projection": [m, n],
        "bf16_bytes_one_matrix": b, "bf16_mib_one_matrix": b / MIB,
        "bf16_gib_one_matrix": b / GIB,
        "pim_tiles_one_gemv": ((m + 31) // 32) * ((n + 31) // 32),
        "scope": "one projection, not a whole FFN/layer/model; down projection reverses axes",
    })

snapshot = inputs["resource_snapshot"]
resources = {
    k.removesuffix("_bytes") + "_gib": v / GIB
    for k, v in snapshot.items() if k.endswith("_bytes")
}
resources["system_swap_used_gib"] = (
    snapshot["SwapTotal_bytes"] - snapshot["SwapFree_bytes"]
) / GIB

source_hashes = {}
for relative in inputs["frozen_source_files"]:
    path = ROOT / relative
    assert path.stat().st_size < 1024 * 1024, "Only small source evidence is allowed"
    source_hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()

assert matrices[1]["bf16_gib"] == 2.0
assert matrices[2]["bf16_gib"] == 8.0
assert ffn[0]["bf16_mib_one_matrix"] == 270.0
assert ffn[1]["bf16_mib_one_matrix"] == 462.0
assert ffn[2]["bf16_gib_one_matrix"] == 1.625
assert weights[-1]["4k_pages_if_contiguous_aligned"] == 197753907

out = {
    "schema": "large-workload-budget-v1",
    "status": "arithmetic estimates; no performance measurement",
    "input_sha256": hashlib.sha256(inputs_path.read_bytes()).hexdigest(),
    "nominal_dense_weight_budgets": weights,
    "single_matrix_budgets": matrices,
    "official_shape_single_ffn_matrix_budgets": ffn,
    "resource_snapshot_time": snapshot["time"],
    "resource_snapshot_gib": resources,
    "source_sha256": source_hashes,
    "arithmetic_assertions_passed": 6,
    "limits": inputs["exclusions"],
}
(HERE / "budget.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps({
    "weights_gib": [x["bf16_weight_gib"] for x in weights],
    "ffn_matrix_mib": [x["bf16_mib_one_matrix"] for x in ffn],
    "resource_snapshot_gib": resources, "arithmetic_assertions_passed": 6,
}, ensure_ascii=False))
