"""Exercise the Linux controller snapshot with a simulated 12 GiB RSS."""
from pathlib import Path
import tempfile
import time
import unittest
import sys
from unittest.mock import patch

if sys.platform == "linux":
    import model_controller as controller


@unittest.skipUnless(sys.platform == "linux", "requires Linux controller interfaces")
class CaptureMemoryTests(unittest.TestCase):
    def test_corrected_capture_observes_task_rss_and_retains_host_reserve(self):
        gib = 1 << 30
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "qwen32b-timing-input-v3"
            cg = Path(tmp) / "pim-qwen32b-timing-input-v3.service"
            root.mkdir()
            cg.mkdir()
            for name, value in (("memory.high", "max"), ("memory.max", "max"), ("memory.swap.max", "0")):
                (cg/name).write_text(value)
            sample = dict(processes=[dict(pid=71, VmRSS=12*gib, VmSwap=0)],
                          events="oom 0\noom_kill 0\n", mem={"MemAvailable": 54*gib}, swap_current=0)
            with patch.multiple(controller, ROOT=root, CG=cg, DEADLINE=time.time()+120), \
                    patch.object(controller, "resources", return_value=sample), \
                    patch.object(controller.os, "sched_getaffinity", return_value={2}):
                result = controller.snapshot(observe_task_ram=True)
                self.assertEqual(result["task_rss_plus_reserve_bytes"], 12*gib+(32<<20))
                sample["mem"]["MemAvailable"] = 31*gib
                with self.assertRaisesRegex(AssertionError, "system memory reserve"):
                    controller.snapshot(observe_task_ram=True)
                self.assertTrue((root/"host-memory-stop.json").is_file())
                sample["mem"]["MemAvailable"] = 54*gib
                (cg/"memory.high").write_text(str(6*gib))
                (cg/"memory.max").write_text(str(7*gib))
                with self.assertRaisesRegex(AssertionError, "cgroup limits changed"):
                    controller.snapshot(observe_task_ram=True)
                with self.assertRaisesRegex(AssertionError, "RSS plus transport reserve"):
                    controller.snapshot()


if __name__ == "__main__":
    unittest.main()
