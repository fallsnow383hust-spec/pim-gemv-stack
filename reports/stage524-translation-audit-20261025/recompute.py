"""Read existing small Stage524 evidence; never launch a workload or simulator."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "reports/stage524-hierarchical-oracle-server/28l-w8-m8"
CASES = ["baseline", "pim_l1", "pte_l1d", "pte_l2", "pte_llc"]
sources = {}


def read_verified(case, filename):
    folder = SOURCE / case
    manifest = json.loads((folder / "RESULT_SHA256.json").read_text())
    path = folder / filename
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == manifest[filename], (case, filename, "historical SHA mismatch")
    sources[path.relative_to(ROOT).as_posix()] = digest
    return json.loads(raw)


rows = []
for case in CASES:
    result = read_verified(case, "results.json")
    measurement = read_verified(case, "replay.json")["summary"]["measurement"]
    config = read_verified(case, "config.json")
    mmu = measurement["mmu"]
    assert measurement["retired"] == result["measurement_instructions"] == 301050042
    assert measurement["cycles"] == result["measurement_cycles"]
    assert result["pim_instructions"] == 12059136
    assert result["pim_translation"]["requests"] == 24118272
    assert mmu["ptw_admission_wait_cycles"]["sum"] == 0
    assert mmu["ptw_queue_wait_cycles"]["sum"] == 0
    assert mmu["prefetch_walks"] == 0
    assert mmu["psc"]["shared_cpu_pim_walks"] == 0
    holders = result["mshr_waits"]
    # Code records STLB reservation before PTW admission, and walk start after
    # admission/queue waits. Both waits are zero in these cases, so holder time
    # equals walk service time. Also reconcile the global service accumulator.
    assert sum(holders[s]["stlb_holder_time"]["sum"] for s in ("cpu", "pim", "prefetch")) == mmu["walk_service_cycles"]["sum"]
    walk = result["requests_including_merged"]["pim"]["walk"]
    holder = holders["pim"]["stlb_holder_time"]
    assert walk["completed"] - walk["merged"] == holder["count"]
    count = holder["count"]
    row = {
        "case": case,
        "instructions": result["measurement_instructions"],
        "cycles": result["measurement_cycles"],
        "ipc": result["measurement_instructions"] / result["measurement_cycles"],
        "pim_l1_miss_requests": result["pim_translation"]["l1_dtlb_misses"],
        "pim_stlb_miss_requests": result["pim_translation"]["stlb_misses"],
        "pim_walk_path_requests": walk["completed"],
        "pim_merged_walk_path_requests": walk["merged"],
        "pim_independent_walks": count,
        "pim_independent_walk_cycles_sum": holder["sum"],
        "pim_independent_walk_cycles_mean": holder["sum"] / count if count else None,
        "pim_request_walk_path_mmu_cycles_sum": walk["service_sum"],
        "pim_request_walk_path_mmu_cycles_mean": walk["service_sum"] / walk["completed"] if walk["completed"] else None,
        "pim_stlb_request_mpki": 1000 * result["pim_translation"]["stlb_misses"] / result["measurement_instructions"],
        "pim_independent_ptw_pki": 1000 * count / result["measurement_instructions"],
        "all_demand_walks": mmu["demand_walks"],
        "all_walker_busy_cycles": mmu["walker_busy_cycles"],
        "all_walker_busy_percent": 100 * mmu["walker_busy_cycles"] / result["measurement_cycles"],
        "pim_pwc": mmu["psc"]["by_demand_consumer"]["pim"],
    }
    rows.append(row)
    if case == "baseline":
        base = result
        base_config = config
        hierarchy = measurement["memory_hierarchy"]
        for level in ("l1d", "l2", "llc"):
            assert hierarchy[level]["miss_merges"] == 0
        physical_pte_reads = hierarchy["pte_latency_cycles"]["count"]
        served = {
            "L1D": hierarchy["l1d"]["translation_hits"],
            "L2": hierarchy["l2"]["translation_hits"],
            "LLC": hierarchy["llc"]["translation_hits"],
            "DRAM": hierarchy["llc"]["translation_misses"],
        }
        assert sum(served.values()) == physical_pte_reads == mmu["memory_transactions"]
        distribution = {k: {"reads": v, "percent": 100 * v / physical_pte_reads} for k, v in served.items()}
    if case.startswith("pte_"):
        assert not config["pim"]["pim_perfect_l1"]
        assert not config["pim"]["pim_perfect_stlb"]
        assert count == 305352
        assert mmu["demand_walks"] == 345322
        for key in ("core", "memory_hierarchy", "simulation"):
            assert config[key] == base_config[key]

for row in rows:
    row["speedup"] = base["measurement_cycles"] / row["cycles"]
    row["cycle_reduction_percent"] = 100 * (1 - row["cycles"] / base["measurement_cycles"])

for name in ("native/mmu/mmu.cc", "native/champsim_stage3/pim_pipeline.cc", "native/champsim_stage3/shared_hierarchy.cc"):
    path = ROOT / "stage524-hierarchical-oracle-v1-source" / name
    sources[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()

out = {
    "schema": "stage524-translation-audit-v1",
    "analysis_date": "2026-10-25 Asia/Shanghai",
    "scope": "Existing Stage524 28-layer DeepSeek, 8 warmup + 8 measured decode; no new execution",
    "historical_binary_sha256": "fc03f8fbbc276f6388ba5adbae959e90f1e47b2b5caa65e0fdedc79f60772e1f",
    "definitions": {
        "request_mpki": "Returned demand request paths, including merged waiters, per 1000 retired mixed CPU/PIM instructions",
        "independent_ptw_pki": "Independent PIM-origin walk executions per 1000 retired mixed CPU/PIM instructions; not distinct virtual pages",
        "walk_service": "Walker start through completion/fill; excludes earlier TLB probes. In this batch equals STLB holder time because both PTW waits are zero",
        "request_latency": "MMU submission through response, including merged waiters; PIM pipeline handoff adds one cycle",
        "pte_distribution": "All CPU+PIM physical TRANSLATION cache-line reads; not PIM-only and not leaf-only",
        "walker_busy": "Cycles with at least one active walker; not CPU stall or an Oracle speedup bound",
    },
    "cases": rows,
    "baseline_pte_service_distribution": distribution,
    "baseline_pte_read_latency": hierarchy["pte_latency_cycles"],
    "source_sha256": sources,
    "verification": {"historical_result_files_verified": 15, "code_files_hashed": 3, "all_assertions_passed": True},
}
(HERE / "derived.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(out["verification"]))
