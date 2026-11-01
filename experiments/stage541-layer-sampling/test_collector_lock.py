import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from collect_once import collection_lock

TEST_TEMP=Path(__file__).resolve().parents[2]/'.tmp'


class CollectorLockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TEST_TEMP.mkdir(exist_ok=True)
        assert TEST_TEMP.resolve().is_relative_to(Path(__file__).resolve().parents[2])

    def test_competing_writer_is_refused_and_lock_is_reusable(self):
        with tempfile.TemporaryDirectory(dir=TEST_TEMP) as directory, patch('collect_once.REPORT',Path(directory)):
            with collection_lock():
                with self.assertRaises(OSError):
                    with collection_lock():self.fail('second writer acquired the lock')
            with collection_lock():pass

    def test_failed_collection_releases_lock(self):
        with tempfile.TemporaryDirectory(dir=TEST_TEMP) as directory, patch('collect_once.REPORT',Path(directory)):
            with self.assertRaisesRegex(RuntimeError,'simulated network failure'):
                with collection_lock():raise RuntimeError('simulated network failure')
            with collection_lock():pass


if __name__=='__main__':unittest.main()
