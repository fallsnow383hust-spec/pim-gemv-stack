"""Matched 32B configurations for experiments with downstream PTE backpressure."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
FROZEN = Path("/dev/shm/pim-four-compute-full64-20261116-side-01a1e3e8")
BUILD = FROZEN / "build"
PIPE = FROZEN / "configs/champsim_pipeline_4level_itlb_4compute.json"
MMU = FROZEN / "configs/champsim_mmu_4level_itlb_8_16.cfg"
PIPE_SHA = "a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3"
MMU_SHA = "e735ed60986786bd5f84ac43433960ed7fd2dcda777df72f96891ce604f164a0"
OLD_BINARY_SHA = "a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85"
BINARY = ROOT / "pim_ooo"
CASES = ("baseline", "mshr-release", "leaf-release", "mshr-only", "pim-l1", "walkers", "walkers-queue")
WINDOWS = ("layer-001", "layer-011", "layer-032", "layer-053", "layer-064", "head_tail", "entry")
WEIGHTS = dict(zip(WINDOWS, (1, 20, 21, 21, 1, 1, 1)))
BASE_RUN = Path("/tmp/pim-four-compute-strata-20261116-v1")
FORMER = Path("/tmp/pim-ptw-capacity-32b-20261117")
GATE = Path.home() / "projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1/gate.jsonl.gz"
ALLOC_ENV = {"LD_PRELOAD": "/usr/lib/x86_64-linux-gnu/libjemalloc.so.2",
             "MALLOC_CONF": "narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0"}

def check(condition, detail):
    if not condition:
        raise ValueError(detail)

def read(path):
    return json.loads(path.read_bytes())

def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()

def profile(case):
    check(case in CASES, "unknown profile")
    release = case in ("leaf-release", "mshr-release", "walkers", "walkers-queue")
    large = case in ("mshr-only", "mshr-release", "walkers", "walkers-queue")
    return dict(l1_mshrs=1088 if large else 8, stlb_mshrs=1088 if large else 16,
                pending_queue=1088 if case == "walkers-queue" else 4,
                walkers=1088 if case in ("walkers", "walkers-queue") else 4,
                page_table_levels=4), release

def config_paths(case, slots=0):
    return (ROOT / "pim-l1.json" if case == "pim-l1" else PIPE,
            ROOT / f"{case}-slots-{slots}.cfg")

def write_configs():
    check(sha(PIPE) == PIPE_SHA and sha(MMU) == MMU_SHA, "frozen settings changed")
    base = dict(line.split() for line in MMU.read_text().splitlines() if line.strip())
    check(all(base[k] == v for k, v in {
        "memory_slots":"4", "memory_ports":"1", "merge_memory_lines":"1", "walk_ports":"1",
        "fill_ports":"1", "itlb_mshrs":"4", "ingress":"1088"}.items()), "unrecognized source configuration")
    pipe = read(PIPE)
    cache = pipe["memory_hierarchy"]
    check(cache["enabled"] and cache["pte_shared"] and pipe["pim"]["bounded_backend"]["groups"] == 4,
          "shared timing hierarchy and four PIM compute groups required")
    pipe["pim"].update(pim_perfect_l1=True, tlb_oracle_normal_lookup=True)
    (ROOT / "pim-l1.json").write_text(json.dumps(pipe, indent=2) + "\n")
    for case in CASES:
        values, release = profile(case)
        for slots in (0, 4, 1088):
            fields = dict(base)
            fields.update(l1_mshrs=str(values["l1_mshrs"]), stlb_mshrs=str(values["stlb_mshrs"]),
                          walkers=str(values["walkers"]), ptw_queue_entries=str(values["pending_queue"]),
                          memory_slots=str(slots))
            if release:
                fields["pwc_leaf_wait_release"] = "1"
            config_paths(case, slots)[1].write_text("".join(f"{k} {v}\n" for k, v in fields.items()))

def verify_summary(summary, case):
    resources, release = profile(case)
    check(summary["status"] == "passed" and summary["mmu_resources"] == resources,
          "runtime MMU configuration differs")
    cfg = summary["mmu_config"]
    check("pte_line_limit" in cfg and cfg["pte_line_limit"] is None, "independent PTE limit is active")
    check(summary["pte_path"] == "shared L1D/L2/LLC/DRAM hierarchy", "PTE timing path")
    check(summary["mmu_final_occupancy"] == [0]*5 and
          summary["instruction_translation"]["final_itlb_mshrs"] == 0, "incomplete drain")
    check(bool(summary.get("pim_perfect_l1_counterfactual")) == (case == "pim-l1") and
          not any(summary.get(k) for k in ("ideal_translation_oracle","perfect_l1_counterfactual","all_demand_l1_hit")),
          "incorrect hit oracle")
    check(summary["instruction_translation"]["itlb_mshrs"] == 4 and
          summary["physical_layout"]["dram_bytes"] == 64*(1<<30), "ITLB or DRAM profile")
    mem = summary["memory_hierarchy"]
    check(mem["pte_issued"] == mem["pte_completed"] > 0, "PTE issue/return balance")
    for interval in (summary, summary["measurement"]):
        m = interval["mmu"]
        leaf = m["leaf_wait"]
        check(m["pte_memory_full_cycles"] == 0 and bool(leaf["release_on_accept"]) == release and
              leaf["release_count"] == leaf["release_completed"], "PTE limit or leaf completion")
        check(interval["translation_requests"] == interval["translation_responses"] and
              interval["data_requests"] == interval["data_responses"], "unmatched responses")
        fetch = interval["instruction_translation"]
        check(fetch["requests"] == fetch["completed"] == fetch["hits"]+fetch["misses"] and fetch["requests"] > 0,
              "instruction translation")
        check(not interval["neighborhood"]["enabled"] and interval["prefetch"]["issued"] == 0,
              "unexpected scan or prefetch")
        if resources["l1_mshrs"] == 1088:
            check(m["l1_mshr_full_cycles"] == m["stlb_mshr_full_cycles"] == 0, "large MSHR bound reached")
        if resources["walkers"] == 1088:
            check(leaf["full_with_queue_cycles"] == 0, "walker bound reached")
        if resources["pending_queue"] == 1088:
            check(m["ptw_queue_full_cycles"] == 0, "pending queue bound reached")
        owners = interval["translation_accounting"]["by_owner"]
        cpu = owners["cpu"]["l1"]
        check(cpu["oracle_resolved_misses"] == cpu["oracle_bypasses"] == 0 and
              cpu["probes"] == cpu["tag_lookups"], "CPU translations idealized")
        if case == "pim-l1":
            for name in ("pim_matrix","pim_vector","pim_other"):
                l1 = owners[name]["l1"]
                check(l1["effective_hits"] == l1["probes"] == l1["tag_lookups"] == owners[name]["requests"]
                      and owners[name]["stlb"]["probes"] == 0, "PIM L1 coverage")
    if release:
        check(summary["mmu"]["leaf_wait"]["release_count"] > 0, "leaf release never exercised")
