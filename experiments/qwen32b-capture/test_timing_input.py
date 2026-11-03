import json
import unittest
from unittest.mock import patch

import local_common

from timing_input import (FIRST, ROUND2, check_cpu_row, check_pim_row, check_transport,
                          check_workload, preflight, tile_at)
from timing_profile import capture_plan


class TimingInputTests(unittest.TestCase):
    def test_x86_offsets(self):
        # The four published accesses from gemv.S; and the partial final
        # group after eight issues in a five-column-tile call.
        self.assertEqual([tile_at(64,64,i) for i in range(4)],
                         [(0,0,0),(1,4096,0),(0,64,64),(1,4160,64)])
        self.assertEqual([tile_at(64,160,i) for i in (7,8,9)],
                         [(3,12352,64),(0,16384,0),(0,16448,64)])
        with self.assertRaises(ValueError):
            tile_at(64,160,10)

    def test_dependencies_and_order(self):
        regs = {"zmm0":219,"zmm1":220,"r8":11,"r9":12,"r10":13,"rax":10,"rcx":9}
        call = {"m":64,"k":64,"matrix_va":8192,"vector_va":16384}
        row = dict(operation="PIM_VMM_ACC", pim_capture="native-instruction", matrix_layout="column-major",
                   slot=0,matrix_va=8192,vector_va=16384,source_registers=[219,220],destination_registers=[219,220],
                   address_source_registers=[11,12,13,10,9],address_inputs=dict(r8=8192,r9=16384,r10=128,rax=32,rcx=32))
        check_pim_row(row,call,0,regs)
        with self.assertRaises(ValueError):
            check_pim_row(row,call,2,regs)
        with self.assertRaises(ValueError):
            check_pim_row(dict(row,source_registers=[]),call,0,regs)

    def test_cpu_store(self):
        row = dict(cpu_opcode="VMOVUPS",is_branch=False,branch_taken=False,source_memory=[],destination_memory=[4092],
                   memory_accesses=[dict(write=True,bytes=64,va=4092)])
        check_cpu_row(row)
        with self.assertRaises(ValueError):
            check_cpu_row(dict(row,destination_memory=[]))

    def test_provenance_without_numeric_files(self):
        contract=json.loads((FIRST/"input-contract.json").read_bytes())
        w=json.loads((ROUND2/"qwen32b-reference/workload.json").read_bytes())
        w.update(traced=True, native_timing_enabled=False, logits_rows=0)
        del w["greedy_prediction_token_ids"]
        note=dict(schema="stage513-capture-routing",coverage_source="Pin native-boundary observer",
                  application_route_counters=False,greedy_scan_in_roi=False)
        check_workload(w,note,contract,traced=True)
        with self.assertRaises(ValueError):
            check_workload(dict(w,decode_input_token_ids=[4108,32]),note,contract,traced=True)
        with self.assertRaises(ValueError):
            check_workload(w,dict(note,application_route_counters=True),contract,traced=True)
        info=preflight()
        self.assertEqual([info[k] for k in ("full_gemv","full_pim","selected_pim")], [898,62469120,13424640])
        self.assertFalse(info["actual_trace_verified"])

    def test_real_zero_frame_receipt_rejected(self):
        t=json.loads((ROUND2/"capture-failure-evidence/receiver-result.json").read_bytes())
        self.assertEqual(t["streams"]["selected"]["frames"],0)
        with self.assertRaisesRegex(ValueError,"no complete trace"):
            check_transport(t,t["label"])

    def test_receiver_retains_trigger_measurement(self):
        snap=dict(available=8*(1<<30)-1, rss=64<<20, disk_free=100<<30)
        with patch.object(local_common,"resource_snapshot",return_value=snap), patch("time.time",return_value=0):
            with self.assertRaises(local_common.AvailableMemoryLow) as failure:
                local_common.guard()
            self.assertIs(failure.exception.snapshot,snap)

    def test_plan_reuses_capture_binary_and_inputs(self):
        old=json.loads((ROUND2/"capture-live.json").read_bytes())["launch"]["argv"]
        plan=capture_plan()
        # Compare against the original actual capture, allowing only its
        # destination to move and the post-ROI final-logits option to go away.
        expected=[s.replace("qwen32b-rss-20261103-v1/",plan["run_name"]+"/") for s in old]
        self.assertEqual(expected[-2],"--final-logits-output")
        self.assertEqual(plan["capture_argv"],expected[:-2])
        self.assertFalse(plan["reference_run_required"])


if __name__ == "__main__":
    unittest.main()
