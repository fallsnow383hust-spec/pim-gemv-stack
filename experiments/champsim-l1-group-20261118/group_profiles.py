"""Seven native 32B windows, two real eight-entry group-MSHR configurations."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PARENT = Path("/tmp/pim-pte-downstream-32b-20261118")
STRATA = Path("/tmp/pim-four-compute-strata-20261116-v1")
CAPACITY = Path("/tmp/pim-ptw-capacity-32b-20261117")
SHARED = Path("/tmp/pim-four-oracle-shared-20261117")
FROZEN = Path("/dev/shm/pim-four-compute-full64-20261116-side-01a1e3e8")
PIPE = FROZEN / "configs/champsim_pipeline_4level_itlb_4compute.json"
BINARY = ROOT / "pim_ooo"
GATE = Path.home()/"projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1/gate.jsonl.gz"
CASES = ("compression","compression-release")
WEIGHTS = {"layer-001":1,"layer-011":20,"layer-032":21,"layer-053":21,"layer-064":1,"head_tail":1,"entry":1}
BASE_BINARY = "87bcec374856856d39ee6c1cf42c676d5bc97c8c79a4b48b2cbaefd3a96cacda"

def check(condition, message):
    if not condition:
        raise ValueError(message)

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def load(path):
    return json.loads(path.read_bytes())

def reference(case):
    check(case in CASES,"unrecognized group mode")
    return "leaf-release" if case == "compression-release" else "baseline"

def configs(case):
    other = PARENT/(reference(case)+"-slots-0.cfg")
    return other, ROOT/(case+".cfg")

def verify(summary, case):
    release = reference(case) == "leaf-release"
    check(summary["status"] == "passed" and summary["mmu_resources"] ==
          dict(l1_mshrs=8,stlb_mshrs=16,pending_queue=4,walkers=4,page_table_levels=4), "MMU configuration")
    check("pte_line_limit" in summary["mmu_config"] and summary["mmu_config"]["pte_line_limit"] is None and
          summary["pte_path"] == "shared L1D/L2/LLC/DRAM hierarchy" and not summary.get("ideal_translation_oracle")
          and not summary.get("perfect_l1_counterfactual") and not summary.get("pim_perfect_l1_counterfactual"),
          "unexpected translation or memory shortcut")
    peaks=summary["mmu"]["l1_stride_peaks"]
    check(0<peaks["groups"]<=8 and 0<peaks["members"]<=64*peaks["groups"] and
          0<peaks["shared_lookup_refs"]<=8 and summary["mmu"]["peak_l1_mshrs"]<=8 and
          summary["mmu"]["peak_stlb_mshrs"]<=16, "group or translation capacity")
    check(summary["mmu_final_occupancy"]==[0]*5 and summary["instruction_translation"]["itlb_mshrs"]==4
          and summary["instruction_translation"]["final_itlb_mshrs"]==0, "MMU drain or ITLB")
    for block in (summary,summary["measurement"]):
        m=block["mmu"]; g=m["l1_stride_compression"]; leaf=m["leaf_wait"]
        matrix=block["translation_accounting"]["by_owner"]["pim_matrix"]["requests"]
        check(g["tagged_matrix_requests"]==matrix and
              g["members_admitted"]==g["members_expanded"]==g["members_completed"]
              and 0<=g["entries_allocated"]==g["entries_freed"]<=g["members_admitted"]<=matrix
              and g["group_entry_cycles"]<=g["member_cycles"] and
              g["member_cycles"]<=64*g["group_entry_cycles"], "group conservation")
        if matrix==0:
            check(g["tagged_l1_hits"]==g["member_cycles"]==g["group_entry_cycles"]==0,
                  "compression attributed to a CPU-only measurement interval")
        check(leaf["release_on_accept"]==release and leaf["release_count"]==leaf["release_completed"]
              and bool(leaf["release_count"])==release and m["pte_memory_full_cycles"]==0, "leaf policy")
        cpu=block["translation_accounting"]["by_owner"]["cpu"]["l1"]
        check(cpu["oracle_bypasses"]==cpu["oracle_resolved_misses"]==0 and
              cpu["probes"]==cpu["tag_lookups"] and block["instruction_translation"]["requests"]>0 and
              block["translation_requests"]==block["translation_responses"] and
              block["data_requests"]==block["data_responses"], "CPU/PIM conservation")
    check(summary["memory_hierarchy"]["pte_issued"]==summary["memory_hierarchy"]["pte_completed"]>0,
          "PTE request conservation")

def matched(group, control):
    check(group["physical_layout"]==control["physical_layout"] and
          group["bounded_backend"]["config"]==control["bounded_backend"]["config"], "physical/PIM layout")
    for field in ("retired","pim_instructions","warmup_instructions","instructions"):
        check(group["measurement"][field]==control["measurement"][field], "work changed: "+field)
