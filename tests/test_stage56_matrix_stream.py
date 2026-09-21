import unittest

from scripts.analyze_stage56_matrix_stream import Event, analyze_policy


class MatrixStreamAnalysisTests(unittest.TestCase):
    def test_stride_training_and_novel_tile_pages(self):
        events = [Event(page * 4096, 100 * 4096, 4096, 2, 0, page, 0)
                  for page in (1, 2, 3, 4)]
        result = analyze_policy(events, 1, lambda event: event.vpn, "vpn")
        self.assertEqual(result["observations"], 4)
        self.assertEqual(result["raw_predictions"], 2)
        self.assertEqual(result["evaluated"], 1)
        self.assertEqual(result["unresolved"], 1)
        self.assertEqual(result["base_page_correct"], 1)
        self.assertEqual(result["base_page_in_current_known"], 2)
        self.assertEqual(result["tile_page_precision"], 1.0)
        self.assertEqual(result["tile_page_recall"], 1.0)
        self.assertEqual(result["novel_page_precision"], 1.0)
        self.assertEqual(result["novel_page_recall"], 1.0)

    def test_byte_predictor_preserves_full_base(self):
        events = [Event(0x1000 + n * 64, 0x90000, 1152, 4, 0, n, 0)
                  for n in range(4)]
        result = analyze_policy(events, 1, lambda event: event.matrix, "byte")
        self.assertEqual(result["raw_predictions"], 2)
        self.assertEqual(result["base_byte_correct"], 1)
        self.assertEqual(result["base_byte_accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
