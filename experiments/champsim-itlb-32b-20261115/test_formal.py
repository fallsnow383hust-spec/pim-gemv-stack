import unittest
from pathlib import Path
from unittest.mock import patch

from formal import process_sample, verify_memory_balance


class FormalRunTest(unittest.TestCase):
    def test_inaccessible_io_does_not_discard_other_process_counters(self):
        def read_proc(path):
            if path.name == 'io':
                raise PermissionError
            if path.name == 'status':
                return 'VmRSS:\t100 kB\n'
            return '42 (task) ' + ' '.join(['S'] + ['0'] * 10 + ['19', '7'])

        with patch.object(Path, 'read_text', autospec=True, side_effect=read_proc):
            self.assertEqual(process_sample(42), {'rss': 102400, 'cpu_ticks': 26})
        with patch.object(Path, 'read_text', side_effect=FileNotFoundError):
            self.assertEqual(process_sample(42), {})

    def test_merged_requests_each_require_a_response(self):
        counters = dict(data_issued=3, data_merges=2, data_completed=5,
                        pte_issued=1, pte_completed=1)
        summary = dict(memory_hierarchy=counters, data_responses=5)
        verify_memory_balance(summary)
        for field in ('data_completed', 'pte_completed'):
            with self.subTest(field=field), patch.dict(counters, {field: counters[field] - 1}):
                with self.assertRaises(RuntimeError):
                    verify_memory_balance(summary)
        with self.assertRaises(RuntimeError):
            verify_memory_balance(dict(summary, data_responses=4))
