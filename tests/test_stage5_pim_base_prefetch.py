import unittest

from pimstack.stage5_pim_base_prefetch import CASE_DEFINITIONS, _validate_matrix_case


def summary(policy="pim_matrix_base_stride"):
    empty_outcomes = {key: 0 for key in
                      ("timely", "late", "redundant", "fault", "evicted",
                       "resident", "cancelled", "not_admitted")}
    return {
        "prefetch": {
            "issued": 0, "adjacent_installs": 0,
            "outcomes": dict(empty_outcomes),
            "outcomes_by_trigger": {"cpu": dict(empty_outcomes), "pim": dict(empty_outcomes)},
            "matrix_base": {
                "observations": 131328 if policy == "pim_matrix_base_stride" else 0,
                "raw_predictions": 4 if policy == "pim_matrix_base_stride" else 0,
                "queued_predictions": 3 if policy == "pim_matrix_base_stride" else 0,
                "evaluated": 3 if policy == "pim_matrix_base_stride" else 0,
                "correct": 2 if policy == "pim_matrix_base_stride" else 0,
                "wrong": 1 if policy == "pim_matrix_base_stride" else 0,
                "timely": 1 if policy == "pim_matrix_base_stride" else 0,
                "late": 1 if policy == "pim_matrix_base_stride" else 0,
                "unresolved": 1 if policy == "pim_matrix_base_stride" else 0,
            },
        },
        "translation_bottleneck": {
            "pim_matrix_base": {"requests": 131328, "completed": 131328},
        },
    }


class Stage56Tests(unittest.TestCase):
    def test_cases_keep_no_prefetch_baseline_and_exclude_eager(self):
        self.assertEqual(CASE_DEFINITIONS[0][1], "none")
        self.assertEqual(CASE_DEFINITIONS[1], ("flattened_pc_stride_d4", "pc_stride", 4))
        self.assertNotIn("adjacent_pte", {case[1] for case in CASE_DEFINITIONS})
        self.assertEqual([case[2] for case in CASE_DEFINITIONS[2:]], [1, 2, 4, 8])

    def test_semantic_prediction_conservation(self):
        case = {"name": "matrix_base_d1",
                "profile": {"translation_prefetch": {"policy": "pim_matrix_base_stride"}},
                "summary": summary()}
        _validate_matrix_case(case)
        case["summary"]["prefetch"]["matrix_base"]["correct"] += 1
        with self.assertRaisesRegex(ValueError, "address outcomes"):
            _validate_matrix_case(case)

    def test_non_base_policy_cannot_collect_role_training(self):
        data = summary("pc_stride")
        data["prefetch"]["matrix_base"]["observations"] = 1
        case = {"name": "flattened_pc_stride_d4",
                "profile": {"translation_prefetch": {"policy": "pc_stride"}},
                "summary": data}
        with self.assertRaisesRegex(ValueError, "inactive matrix-base"):
            _validate_matrix_case(case)


if __name__ == "__main__":
    unittest.main()
