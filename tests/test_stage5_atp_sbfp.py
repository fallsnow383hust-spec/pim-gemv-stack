import unittest

from pimstack.stage5_atp_sbfp import CASE_DEFINITIONS, _normalize_post_stlb_pb


class Stage55MetricsTests(unittest.TestCase):
    def test_formal_cases_never_include_adjacent_eager(self):
        self.assertEqual(CASE_DEFINITIONS[0][1]["policy"], "none")
        self.assertNotIn("adjacent_pte", {case[1]["policy"] for case in CASE_DEFINITIONS})

    def test_post_stlb_pb_hit_is_counted_as_stlb_miss_once(self):
        old = {"translation_bottleneck": {
            "cpu": {"completed": 10, "l1_dtlb_hits": 4, "prefetch_buffer_hits": 2,
                    "stlb_hits": 1, "stlb_misses": 3, "stlb_miss_rate": 0.75},
            "pim": {"completed": 8, "l1_dtlb_hits": 2, "prefetch_buffer_hits": 1,
                    "stlb_hits": 2, "stlb_misses": 3, "stlb_miss_rate": 0.6},
        }}
        _normalize_post_stlb_pb(old)
        self.assertEqual(old["translation_bottleneck"]["cpu"]["stlb_misses"], 5)
        self.assertEqual(old["translation_bottleneck"]["pim"]["stlb_misses"], 4)
        _normalize_post_stlb_pb(old)
        self.assertEqual(old["translation_bottleneck"]["cpu"]["stlb_misses"], 5)
        self.assertAlmostEqual(old["translation_bottleneck"]["cpu"]["stlb_miss_rate"], 5 / 6)


if __name__ == "__main__":
    unittest.main()
