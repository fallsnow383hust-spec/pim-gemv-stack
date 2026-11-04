import copy
import json
from pathlib import Path
import unittest

from collect_metrics import HERE, collect, derived_rates, leaf_rows


CONTRACT = json.loads((HERE / "contract.json").read_text(encoding="utf-8"))
REPO = HERE.parents[1]
HISTORICAL = REPO / "reports/stage541-layer-sampling/evidence/runs/qwen7b-layer-005-w1-baseline"


def fixture():
    tlb = dict(tag_hits=1, tag_misses=1, tag_lookups=2,
               effective_hits=1, effective_misses=1, probes=2)
    owner = dict(requests=2, completed=2, completed_walks=1, walk_cycles=7,
                 l1=copy.deepcopy(tlb), stlb=copy.deepcopy(tlb))
    owners = {key: copy.deepcopy(owner) for key in
              ("cpu", "pim_matrix", "pim_vector", "pim_other", "prefetch")}
    return dict(summary=dict(status="passed", whole_run_new_peak=17, measurement=dict(
        cycles=10, instructions=6, retired=6, cpu_instructions=4, pim_instructions=2,
        cycle_partition=dict(translation=3, execution=7),
        translation_requests=10, translation_responses=10, data_requests=2, data_responses=2,
        translation_accounting=dict(retired_architectural_instructions=6, by_owner=owners))))


class ExportTests(unittest.TestCase):
    def test_mpki_denominators_and_wait_are_not_slowdown(self):
        result = collect(fixture(), CONTRACT)
        rows = {r["metric"]: r for r in result["derived"]}
        arch = rows["pim_all.l1.tag_mpki_architectural"]
        pim = rows["pim_all.l1.tag_misses_per_1000_pim"]
        self.assertEqual((arch["numerator"], arch["denominator"], arch["value"]), (3, 6, 500))
        self.assertEqual((pim["denominator"], pim["value"]), (2, 1500))
        self.assertNotIn("speedup", rows)

    def test_zero_walk_denominator_is_null_not_zero(self):
        m = fixture()["summary"]["measurement"]
        m["translation_accounting"]["by_owner"]["prefetch"].update(completed_walks=0, walk_cycles=0)
        row = next(r for r in derived_rates(m) if r["metric"] == "prefetch.mean_independent_walk_cycles")
        self.assertIsNone(row["value"])
        self.assertEqual(row["missing_reason"], "zero denominator")

    def test_new_fields_and_empty_values_are_retained(self):
        out = fixture()
        out["summary"]["measurement"]["new_observer"] = {"a/b": [1, None], "~": {}, "empty": []}
        result = collect(out, CONTRACT)
        self.assertEqual(result["raw_summary"], out["summary"])
        flat = dict(leaf_rows(result["raw_summary"]))
        self.assertIsNone(flat["/measurement/new_observer/a~1b/1"])
        self.assertEqual(flat["/measurement/new_observer/~0"], {})
        self.assertEqual(flat["/measurement/new_observer/empty"], [])
        self.assertEqual(flat["/whole_run_new_peak"], 17)

    def test_missing_observers_and_separate_cases_are_visible(self):
        coverage = {r["id"]: r for r in collect(fixture(), CONTRACT)["coverage"]}
        self.assertEqual(coverage["ptw_timing"]["state"], "missing_result_fields")
        self.assertEqual(coverage["eviction_reuse"]["state"], "observer_integration_required_before_32b_replay")
        self.assertEqual(coverage["paired_effect"]["state"], "separate_paired_runs_required")

    def test_incomplete_cycles_are_rejected(self):
        out = fixture()
        out["summary"]["measurement"]["cycles"] += 1
        with self.assertRaisesRegex(ValueError, "cycle partition"):
            collect(out, CONTRACT)

    def test_wrong_mpki_denominator_is_rejected(self):
        out = fixture()
        out["summary"]["measurement"]["translation_accounting"]["retired_architectural_instructions"] = 2
        with self.assertRaisesRegex(ValueError, "MPKI denominator"):
            collect(out, CONTRACT)

    def test_non_drained_and_corrupt_tlb_counts_are_rejected(self):
        out = fixture()
        out["summary"]["measurement"]["translation_responses"] -= 1
        with self.assertRaisesRegex(ValueError, "not drained"):
            collect(out, CONTRACT)
        out = fixture()
        out["summary"]["measurement"]["translation_accounting"]["by_owner"]["cpu"]["l1"]["tag_misses"] += 1
        with self.assertRaisesRegex(ValueError, "tag count"):
            collect(out, CONTRACT)

    def test_failed_or_functional_only_output_is_rejected(self):
        out = fixture()
        out["summary"]["status"] = "failed"
        with self.assertRaises(ValueError):
            collect(out, CONTRACT)
        with self.assertRaisesRegex(ValueError, "timed measurement"):
            collect({"summary": {"status": "passed"}}, CONTRACT)

    def test_nonfinite_new_counter_is_rejected(self):
        out = fixture()
        out["summary"]["unrecognized_counter"] = float("nan")
        with self.assertRaisesRegex(ValueError, "non-finite"):
            collect(out, CONTRACT)

    def test_contract_references_are_real_and_ids_unique(self):
        families = CONTRACT["families"]
        self.assertEqual(len(families), len({f["id"] for f in families}))
        for family in families:
            for source in family["source_references"]:
                self.assertTrue((REPO / source).is_file(), source)

    @unittest.skipUnless((HISTORICAL / "output.json").is_file(), "historical small output unavailable")
    def test_existing_7b_result_matches_published_counts_without_replay(self):
        out = json.loads((HISTORICAL / "output.json").read_bytes())
        prior = json.loads((HISTORICAL / "metrics.json").read_bytes())
        result = collect(out, CONTRACT)
        rows = {r["metric"]: r for r in result["derived"]}
        self.assertEqual(result["raw_summary"], out["summary"])
        self.assertEqual(result["raw_summary"]["measurement"]["cycles"], prior["cycles"])
        self.assertEqual(rows["pim_all.mean_independent_walk_cycles"]["denominator"], prior["independent_pim_walks"])
        self.assertAlmostEqual(rows["pim_all.stlb.tag_mpki_architectural"]["value"], prior["pim_stlb_tag_misses_mpki"])


if __name__ == "__main__":
    unittest.main()
