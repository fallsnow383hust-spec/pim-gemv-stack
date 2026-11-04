"""Exercise the Linux controller snapshot with a simulated 12 GiB RSS."""
from pathlib import Path
import copy
import json
import tempfile
import time
import unittest
import sys
from unittest.mock import patch

if sys.platform == "linux":
    import model_controller as controller


@unittest.skipUnless(sys.platform == "linux", "requires Linux controller interfaces")
class CaptureMemoryTests(unittest.TestCase):
    def test_external_bridge_trigger_is_kept_when_later_read_is_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'qwen32b-timing-input-v3'
            cg=Path(tmp)/'pim-qwen32b-timing-input-v3.service'
            root.mkdir();cg.mkdir()
            for name,value in (('memory.high','max'),('memory.max','max'),('memory.swap.max','0')):
                (cg/name).write_text(value)
            dest=root/'qwen32b-first-v1';dest.mkdir()
            bridge=dict(pid=72,start_ticks=340,pgid=72,sid=72,
                        command=f'python3 -B {root}/stream_bridge.py {dest} selected ',
                        VmRSS=18<<20,VmSwap=4096)
            (dest/'bridge-identity.json').write_text(json.dumps(bridge))
            sample=dict(time=12,processes=[dict(pid=71,start_ticks=300,VmRSS=12<<30,VmSwap=0)],
                        events='oom 0\noom_kill 0\n',mem={'MemAvailable':54<<30},swap_current=0)
            with patch.multiple(controller,ROOT=root,CG=cg,DEADLINE=time.time()+120), \
                    patch.object(controller,'resources',side_effect=lambda _:copy.deepcopy(sample)) as read, \
                    patch.object(controller,'proc',side_effect=lambda _:copy.deepcopy(bridge)), \
                    patch.object(controller.os,'sched_getaffinity',return_value={2}):
                with self.assertRaisesRegex(AssertionError,'swap') as raised:
                    controller.snapshot(observe_task_ram=True)
                path=root/raised.exception.trigger_receipt
                original=path.read_bytes()
                saved=json.loads(original)
                self.assertEqual(read.call_count,1)
                self.assertEqual(saved['swap_current_bytes'],0)
                self.assertEqual([(p['pid'],p['start_ticks'],p['VmSwap'])
                                  for p in saved['processes_with_swap']],[(72,340,4096)])
                self.assertEqual({p['pid'] for p in saved['sample']['processes']},{71,72})
                bridge['VmSwap']=0
                controller.snapshot(observe_task_ram=True)
                self.assertEqual(path.read_bytes(),original)
                self.assertEqual(len(list(root.glob('swap-trigger-*.json'))),1)

    def test_cgroup_swap_is_retained_even_without_swapped_live_process(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(controller,'ROOT',Path(tmp)):
            sample=dict(swap_current=8192,processes=[dict(pid=71,VmSwap=0)])
            with self.assertRaisesRegex(AssertionError,'swap') as raised:
                controller.check_swap(sample)
            data=json.loads((Path(tmp)/raised.exception.trigger_receipt).read_bytes())
            self.assertEqual(data['swap_current_bytes'],8192)
            self.assertEqual(data['processes_with_swap'],[])
            self.assertEqual(data['sample'],sample)

    def test_separate_guard_failures_do_not_overwrite_receipts(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(controller,'ROOT',Path(tmp)):
            receipts=[]
            for pid in (71,72):
                with self.assertRaises(AssertionError) as raised:
                    controller.check_swap(dict(swap_current=0,processes=[dict(pid=pid,VmSwap=4096)]))
                receipts.append(Path(tmp)/raised.exception.trigger_receipt)
            self.assertNotEqual(*receipts)
            self.assertEqual([json.loads(p.read_bytes())['processes_with_swap'][0]['pid']
                              for p in receipts],[71,72])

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
