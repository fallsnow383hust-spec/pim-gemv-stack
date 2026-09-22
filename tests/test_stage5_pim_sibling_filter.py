from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from pimstack.stage5_atp_sbfp import OUTCOME_KEYS
from pimstack.stage5_bottleneck import _sha256
from pimstack.stage5_pim_sibling_filter import (
    CASE_DEFINITIONS, CONSUMER_GROUPS, EXECUTION_ORDER, PAIRS, TARGET_GROUPS,
    _can_reuse, _case_fingerprint, _paired_metrics, _validate_pairs, _validate_prefetch,
)


ROOT = Path(__file__).resolve().parents[1]


def profiles():
    base = json.loads((ROOT / "configs/stage5_pim_sibling_filter.json").read_text(encoding="utf-8"))
    cases = []
    for name, overrides in CASE_DEFINITIONS:
        profile = deepcopy(base)
        profile["translation_prefetch"].update(overrides)
        cases.append({"name": name, "profile": profile, "mmu_config": {"walkers": 4}})
    return cases


def cohort_case(suppress=False):
    empty = {key: 0 for key in OUTCOME_KEYS}
    outcomes = dict(empty, timely=1, late=1)
    footprint = {group: deepcopy(empty) for group in TARGET_GROUPS}
    footprint["pim_known_instruction_page"] = deepcopy(outcomes)
    return {"name": "synthetic", "profile": {"translation_prefetch": {"suppress_known_pim_pages": suppress}},
            "summary": {"prefetch": {
                "suppress_known_pim_pages": suppress, "adjacent_installs": 0, "issued": 2,
                "outcomes": outcomes,
                "outcomes_by_trigger": {"cpu": deepcopy(empty), "pim": deepcopy(outcomes)},
                "outcomes_by_source": {"sbfp": deepcopy(outcomes)},
                "outcomes_by_target_footprint": footprint,
                "issued_by_target_footprint": {"cpu_trigger": 0, "pim_known_instruction_page": 2,
                                                "pim_outside_instruction_page": 0},
                "useful_by_consumer": {group: {"timely": 1, "late": 1} for group in CONSUMER_GROUPS},
            }}}


class Stage57FilterExperimentTests(unittest.TestCase):
    def test_pairs_only_differ_by_switch_and_execution_is_complete(self):
        cases = profiles()
        _validate_pairs(cases)
        self.assertEqual(len(cases), 11)
        self.assertEqual(set(EXECUTION_ORDER), {case["name"] for case in cases})
        self.assertEqual(len(EXECUTION_ORDER), len(cases))
        self.assertEqual(EXECUTION_ORDER[0], "atp_sbfp_cold_filter_off")
        self.assertEqual(cases[0]["profile"]["translation_prefetch"]["policy"], "none")
        self.assertFalse(any("adjacent" in c["profile"]["translation_prefetch"]["policy"] for c in cases))
        cases[2]["profile"]["pim"]["latency"] = 33
        with self.assertRaisesRegex(ValueError, "differ beyond"):
            _validate_pairs(cases)

    def test_historical_timing_profile_is_preserved(self):
        historical = json.loads((ROOT / "configs/stage5_atp_sbfp.json").read_text(encoding="utf-8"))
        current = profiles()[0]["profile"]
        for key in ("core", "pim", "memory_hierarchy", "simulation"):
            self.assertEqual(current[key], historical[key])
        current_prefetch = deepcopy(current["translation_prefetch"])
        self.assertTrue(current_prefetch.pop("suppress_known_pim_pages"))
        self.assertEqual(current_prefetch, historical["translation_prefetch"])

    def test_footprint_and_consumer_groups_have_distinct_semantics(self):
        case = cohort_case()
        # All three consumer groups can observe both tickets due to demand merging.
        # Their sum can exceed issued, while footprint groups must partition issued.
        self.assertTrue(_validate_prefetch(case)["consumer_groups_nonexclusive"])
        case["summary"]["prefetch"]["issued_by_target_footprint"]["pim_known_instruction_page"] = 1
        with self.assertRaisesRegex(ValueError, "cohort disagree"):
            _validate_prefetch(case)

    def test_on_switch_cannot_issue_current_instruction_ticket(self):
        with self.assertRaisesRegex(ValueError, "filter-on issued"):
            _validate_prefetch(cohort_case(suppress=True))

    def test_source_initialization_inflation_is_rejected(self):
        case = cohort_case()
        case["summary"]["prefetch"]["outcomes_by_source"]["spurious"] = dict.fromkeys(OUTCOME_KEYS, 1)
        with self.assertRaisesRegex(ValueError, "outcomes_by_source does not conserve"):
            _validate_prefetch(case)

    def test_fingerprint_covers_binary_trace_source_and_case_switch(self):
        provenance = {"binary_sha256": "binary", "trace_sha256": "trace", "source_sha256": "source"}
        profile = {"translation_prefetch": {"suppress_known_pim_pages": True}}
        fingerprint = _case_fingerprint(provenance, profile, {"walkers": 4})
        for field in provenance:
            changed = dict(provenance, **{field: "changed"})
            self.assertNotEqual(fingerprint, _case_fingerprint(changed, profile, {"walkers": 4}))
        profile["translation_prefetch"]["suppress_known_pim_pages"] = False
        self.assertNotEqual(fingerprint, _case_fingerprint(provenance, profile, {"walkers": 4}))

    def test_resume_rejects_modified_audit_or_unvalidated_case(self):
        with tempfile.TemporaryDirectory() as folder:
            audit, profile, mmu = (Path(folder) / name for name in ("audit.json", "profile.json", "mmu.config"))
            audit.write_text('{"summary": {}}', encoding="utf-8")
            profile.write_text("profile", encoding="utf-8")
            mmu.write_text("mmu", encoding="utf-8")
            prior = {"fingerprint": "same", "validation": {"status": "passed"}, "audit_sha256": _sha256(audit)}
            self.assertTrue(_can_reuse(prior, "same", audit, profile, mmu, "profile", "mmu"))
            self.assertFalse(_can_reuse(prior, "changed", audit, profile, mmu, "profile", "mmu"))
            self.assertFalse(_can_reuse(prior, "same", audit, profile, mmu, "different", "mmu"))
            audit.write_text('{"summary": {"cycles": 1}}', encoding="utf-8")
            self.assertFalse(_can_reuse(prior, "same", audit, profile, mmu, "profile", "mmu"))
            prior["audit_sha256"] = _sha256(audit)
            prior["validation"]["status"] = "failed"
            self.assertFalse(_can_reuse(prior, "same", audit, profile, mmu, "profile", "mmu"))

    def test_paired_delta_sign_and_walk_counts(self):
        # The on case already has prefetch walks, so off/on total traffic must
        # include both demand and prefetch rather than divide by on demand only.
        keys = ("pim_service_cycles_avg", "pim_critical_all_translation_avg", "pim_critical_all_translation_p95",
                "pim_slowest_tail_avg", "pim_slowest_tail_p95", "pim_isa_address_to_complete_avg",
                "pim_isa_address_to_complete_p95", "pim_isa_translation_to_issue_avg", "pim_pb_hits",
                "pim_dtlb_misses", "pim_stlb_misses", "issued", "timely", "late", "queue_dropped",
                "ptw_admission_wait_avg", "ptw_queue_wait_avg", "walk_service_avg", "pte_latency_avg",
                "walker_saturated_cycles", "peak_queue", "peak_outstanding", "dram_read_delta",
                "l1d_cpu_data_miss_delta", "l2_cpu_data_miss_delta", "llc_cpu_data_miss_delta",
                "l1_mshr_full_cycles_delta", "stlb_mshr_full_cycles_delta", "ptw_queue_full_cycles_delta",
                "walker_blocked_cycles_delta")
        on = {"name": "on", "metrics": dict.fromkeys(keys, 0), "summary": {"memory_hierarchy": {"pte_issued": 15}}}
        on["metrics"].update(cycles=100, demand_walks=10, prefetch_walks=4)
        off = deepcopy(on)
        off["name"] = "off"
        off["metrics"].update(cycles=80, demand_walks=6, prefetch_walks=5, dram_read_delta=3)
        pair = _paired_metrics(on, off)
        self.assertEqual(pair["speedup_off_vs_on"], 1.25)
        self.assertEqual(pair["deltas"]["cycles"], -20)
        self.assertEqual(pair["deltas"]["total_walks"], -3)
        self.assertEqual(pair["deltas"]["dram_read"], 3)


if __name__ == "__main__":
    unittest.main()
