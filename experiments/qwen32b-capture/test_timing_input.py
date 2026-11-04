import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import local_common
import receive_stream

from timing_input import (FIRST, ROUND2, check_cpu_row, check_pim_row, check_stream_header, check_stream_identity, check_transport,
                          check_workload, preflight, tile_at)
from timing_profile import begin_audit, capture_plan, receiver_guard, RUN_NAME, WINDOWS_RUN, SERVER_RAM_RUN, SERVICE_STREAM_RUN


class TimingInputTests(unittest.TestCase):
    def test_control_frame_without_instruction_identity(self):
        # Frozen sample_inventory.inc emits this positional frame without core/thread.
        expected = dict(seq=18, decode_index=0, segment=0, keep=False)
        row = dict(expected, event="SAMPLE_SEGMENT", cpu_instruction_index=18)
        self.assertTrue(check_stream_header(row, expected, (2, 0)))
        with self.assertRaisesRegex(ValueError, "order or fields"):
            check_stream_header(dict(row, segment=1), expected, (2, 0))
        with self.assertRaisesRegex(ValueError, "extra control"):
            check_stream_header(row, None, (2, 0))

    def test_instruction_identity_cannot_conflict_with_sidecar(self):
        for event in ("CPU_INSTR", "PIM_OP"):
            with self.subTest(event=event):
                self.assertFalse(check_stream_header(dict(event=event, core_id=2, thread_id=0), None, (2, 0)))
                with self.assertRaisesRegex(ValueError, "core or thread"):
                    check_stream_header(dict(event=event, core_id=0, thread_id=0), None, (2, 0))
                with self.assertRaisesRegex(ValueError, "core or thread"):
                    check_stream_header(dict(event=event, core_id=2, thread_id=1), None, (2, 0))
                with self.assertRaisesRegex(ValueError, "core or thread"):
                    check_stream_header(dict(event=event, core_id=2), None, (2, 0))

    def test_three_real_record_types_and_strict_sidecar_identity(self):
        f = json.loads((Path(__file__).parent / "fixtures/native-stream-headers.json").read_bytes())
        markers = [f["trace_meta"], f["trace_summary"]]
        identity = check_stream_identity(markers)
        self.assertEqual(identity, (2, 0))
        control, cpu, pim = f["rows"]
        self.assertTrue(check_stream_header(control, dict(seq=18, decode_index=0, segment=0, keep=False), identity))
        for row in (cpu, pim):
            self.assertNotIn("core_id", row)
            self.assertNotIn("thread_id", row)
            self.assertFalse(check_stream_header(row, None, identity))
        check_cpu_row(cpu)
        check_pim_row(pim, f["first_pim_call"], 0, f["trace_meta"]["register_map"])
        for changed in (dict(markers[0], core_id=0), dict(markers[0], strict_single_thread=False)):
            with self.assertRaises(ValueError):
                check_stream_identity([changed, markers[1]])
        for field, value in (("core_migrations", 1), ("single_thread_violations", 1),
                             ("roi_instructions_by_thread", {"1": markers[1]["total_instructions"]})):
            with self.assertRaises(ValueError):
                check_stream_identity([markers[0], dict(markers[1], **{field: value})])

    def test_diagnosed_audit_recovery_is_once_and_preserves_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / SERVICE_STREAM_RUN
            root.mkdir()
            original = b'{"error":"KeyError(\'core_id\')"}'
            (root / "timing-input-audit.once").write_bytes(b"original audit\n")
            (root / "timing-input-audit-failure.json").write_bytes(original)
            (root / "audit-core-id-diagnosis.json").write_text(json.dumps(dict(
                rows=[dict(row=dict(event="SAMPLE_SEGMENT"))],
                original_identity_expression_error=dict(error="KeyError('core_id')"))))
            with self.assertRaises(FileExistsError):
                begin_audit(root)
            failure = begin_audit(root, resume_control_frame=True)
            self.assertEqual(failure, "timing-input-audit-control-frame-recovery-failure.json")
            with self.assertRaises(FileExistsError):
                begin_audit(root, resume_control_frame=True)
            self.assertEqual((root / "timing-input-audit-failure.json").read_bytes(), original)
            self.assertEqual((root / "timing-input-audit.once").read_bytes(), b"original audit\n")

    def test_unrelated_audit_failure_cannot_use_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / SERVICE_STREAM_RUN
            root.mkdir()
            (root / "timing-input-audit.once").touch()
            (root / "timing-input-audit-failure.json").write_text('{"error":"CRC failure"}')
            (root / "audit-core-id-diagnosis.json").write_text(json.dumps(dict(
                rows=[dict(row=dict(event="SAMPLE_SEGMENT"))],
                original_identity_expression_error=dict(error="KeyError('core_id')"))))
            with self.assertRaisesRegex(ValueError, "not the diagnosed"):
                begin_audit(root, resume_control_frame=True)
            self.assertFalse((root / "timing-input-audit-control-frame-recovery.once").exists())

    def test_native_record_repair_preserves_both_previous_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / SERVICE_STREAM_RUN
            root.mkdir()
            for name in ("timing-input-audit.once", "timing-input-audit-control-frame-recovery.once"):
                (root / name).write_text("preserved\n")
            for name in ("timing-input-audit-failure.json", "timing-input-audit-control-frame-recovery-failure.json"):
                (root / name).write_text(json.dumps(dict(error="KeyError('core_id')", traceback="check_stream_header")))
            (root / "audit-instruction-schema-diagnosis.json").write_text(json.dumps(dict(
                event_examples={event: dict(row=dict(event=event)) for event in ("SAMPLE_SEGMENT", "CPU_INSTR", "PIM_OP")})))
            self.assertEqual(begin_audit(root, resume_record_schema=True), "timing-input-audit-record-schema-failure.json")
            with self.assertRaises(FileExistsError):
                begin_audit(root, resume_record_schema=True)
            self.assertEqual((root / "timing-input-audit.once").read_text(), "preserved\n")
            self.assertEqual((root / "timing-input-audit-control-frame-recovery.once").read_text(), "preserved\n")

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
        self.assertEqual(capture_plan(WINDOWS_RUN)["capture_argv"],
                         [s.replace(RUN_NAME + "/", WINDOWS_RUN + "/") for s in plan["capture_argv"]])
        self.assertEqual(capture_plan(SERVER_RAM_RUN)["capture_argv"],
                         [s.replace(RUN_NAME + "/", SERVER_RAM_RUN + "/") for s in plan["capture_argv"]])

    def test_windows_archive_keeps_disk_and_deadline_checks(self):
        snapshot = dict(available=1<<30, rss=2<<30, disk_free=31<<30)
        with patch.object(local_common, "resource_snapshot", return_value=snapshot), patch("time.time", return_value=0):
            with self.assertRaisesRegex(AssertionError, "disk reserve"):
                receiver_guard(WINDOWS_RUN)()
            snapshot["disk_free"] = 32<<30
            self.assertIs(receiver_guard(WINDOWS_RUN)(), snapshot)
            self.assertIs(receiver_guard(SERVER_RAM_RUN)(), snapshot)
            with self.assertRaises(local_common.AvailableMemoryLow):
                receiver_guard(RUN_NAME)()
        with patch("time.time", return_value=4102444800):
            with self.assertRaisesRegex(AssertionError, "deadline"):
                receiver_guard(WINDOWS_RUN)()

    def test_windows_receiver_waits_below_old_floor_and_persists_frames(self):
        label = "qwen32b-first-v1"
        payload = gzip.compress(b"test trace")
        digest = hashlib.sha256(payload)
        def frame(stream, data):
            return receive_stream.FRAME.pack(stream, 0, len(data), hashlib.sha256(data).digest()) + data
        handshake = json.dumps({"streams": ["selected"]}).encode()
        footer = json.dumps({"status": "complete", "streams": {"selected": {
            "gzip_bytes": len(payload), "gzip_sha256": digest.hexdigest(), "frames": 1}}}).encode()
        checked_while_idle = threading.Event()
        class Pipe(io.BytesIO):
            def read(self, n):
                if self.tell() == 0 and not checked_while_idle.wait(5):
                    raise TimeoutError("idle receiver watchdog did not check resources")
                return super().read(n)
        pipe = Pipe(frame(254, handshake) + frame(0, payload) + frame(255, footer))
        def snapshot():
            if threading.current_thread() is not threading.main_thread():
                checked_while_idle.set()
            return dict(available=8409874432, rss=21950464, disk_free=100<<30)
        bridge = Mock(pid=12345, stdout=pipe)
        bridge.wait.return_value = 0
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"AUTHORIZATION.json").write_text('{"deadline_utc":"2100-01-01T00:00:00Z"}')
            with patch.object(local_common, "REPORT", root), patch.object(receive_stream, "REPORT", root), \
                    patch.object(local_common, "resource_snapshot", side_effect=snapshot), \
                    patch.object(receive_stream, "single_cpu"), patch.object(sys, "argv", ["receive", label, "selected"]), \
                    patch.object(receive_stream.subprocess, "Popen", return_value=bridge):
                receive_stream.main(resource_guard=receiver_guard(WINDOWS_RUN))
            receipt = json.loads((root/(label+"-transport.json")).read_bytes())
            self.assertEqual(receipt["status"], "complete")
            part = receipt["streams"]["selected"]["parts"][0]
            self.assertEqual((root/"traces"/label/part["file"]).read_bytes(), payload)
            self.assertEqual(part["sha256"], digest.hexdigest())
            bridge.terminate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
