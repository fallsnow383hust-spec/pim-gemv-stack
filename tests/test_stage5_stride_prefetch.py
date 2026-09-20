import unittest

from pimstack.stage5_stride_prefetch import prefetch_metrics


def case(name, cycles, demand_walks, prefetch_walks, demand_pte, prefetch_pte,
         pte_lines, dram_reads, outcomes=None, issued=0):
    outcomes = outcomes or {
        "timely": 0, "late": 0, "redundant": 0, "fault": 0,
        "evicted": 0, "resident": 0, "cancelled": 0,
    }
    return {
        "name": name,
        "summary": {
            "cycles": cycles,
            "prefetch_drain_cycles": 3 if issued else 0,
            "prefetch": {
                "issued": issued,
                "queue_dropped": 0,
                "peak_queue": 2,
                "peak_outstanding": 1,
                "outcomes": outcomes,
                "outcomes_by_trigger": {"cpu": outcomes, "pim": {key: 0 for key in outcomes}},
                "candidate_queue_wait_cycles_p50": 1,
                "candidate_queue_wait_cycles_p95": 2,
                "timely_lead_cycles_p50": 7,
                "timely_lead_cycles_p95": 9,
                "late_remaining_cycles_p50": 5,
                "late_remaining_cycles_p95": 8,
            },
            "mmu": {
                "demand_walks": demand_walks,
                "prefetch_walks": prefetch_walks,
                "demand_pte_references": demand_pte,
                "prefetch_pte_references": prefetch_pte,
                "l1_mshr_full_cycles": 10,
                "stlb_mshr_full_cycles": 11,
                "ptw_queue_full_cycles": 12,
                "walker_blocked_cycles": 13,
            },
            "memory_hierarchy": {
                "pte_issued": pte_lines,
                "dram": {"read_row_hits": dram_reads // 2, "read_row_misses": dram_reads - dram_reads // 2},
                "l1d": {"data_misses": 20},
                "l2": {"data_misses": 21},
                "llc": {"data_misses": 22},
            },
            "translation_bottleneck": {
                "pim_critical_subaddress": {"slowest_only_tail_cycles_avg": 4.0},
            },
        },
    }


class Stage54MetricsTests(unittest.TestCase):
    def test_accuracy_timeliness_and_amplification_are_separate(self):
        baseline = case("baseline", 1000, 100, 0, 400, 0, 80, 60)
        outcomes = {
            "timely": 30, "late": 10, "redundant": 20, "fault": 5,
            "evicted": 25, "resident": 10, "cancelled": 0,
        }
        current = case("pc_stride_d1", 900, 70, 100, 280, 400, 130, 95, outcomes, 100)

        metrics = prefetch_metrics(baseline, current)

        self.assertAlmostEqual(metrics["strict_accuracy"], 0.30)
        self.assertAlmostEqual(metrics["useful_accuracy"], 0.40)
        self.assertAlmostEqual(metrics["timeliness"], 0.75)
        self.assertAlmostEqual(metrics["demand_walk_reduction"], 0.30)
        self.assertAlmostEqual(metrics["total_walk_amplification"], 1.70)
        self.assertAlmostEqual(metrics["pte_reference_amplification"], 1.70)
        self.assertAlmostEqual(metrics["pte_line_amplification"], 1.625)
        self.assertEqual(metrics["dram_read_delta"], 35)
        self.assertAlmostEqual(metrics["redundant_rate"], 0.20)
        self.assertAlmostEqual(metrics["unused_rate"], 0.35)

    def test_zero_issued_prefetches_return_na_ratios(self):
        baseline = case("baseline", 1000, 100, 0, 400, 0, 80, 60)
        current = case("pc_stride_d1", 1000, 100, 0, 400, 0, 80, 60)

        metrics = prefetch_metrics(baseline, current)

        self.assertIsNone(metrics["strict_accuracy"])
        self.assertIsNone(metrics["useful_accuracy"])
        self.assertIsNone(metrics["timeliness"])


if __name__ == "__main__":
    unittest.main()
