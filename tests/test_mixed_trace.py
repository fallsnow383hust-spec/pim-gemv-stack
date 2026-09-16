from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from pimstack.mixed_trace import (
    CPU_TRACE_RECORD,
    MIXED_SCHEMA,
    build_mixed_trace,
    scan_mixed_trace,
    write_mixed_trace,
)


def cpu_record(pc: int, src: tuple[int, ...] = (), dst: tuple[int, ...] = (), load: int = 0) -> bytes:
    src4 = list(src) + [0] * (4 - len(src))
    dst2 = list(dst) + [0] * (2 - len(dst))
    return CPU_TRACE_RECORD.pack(pc, 0, 0, *dst2[:2], *src4[:4], 0, 0, load, 0, 0, 0)


class MixedTraceTests(unittest.TestCase):
    def sidecar(self, path: Path, *, end_index: int = 1, violations: int = 0,
                result_dtype: str = "bf16") -> None:
        register_map = {f"zmm{i}": 64 + i for i in range(31)}
        register_map.update({f"r{i}": 100 + i for i in range(8, 12)})
        records = [
            {
                "event": "TRACE_META",
                "schema": "pim-marker-sidecar-v1",
                "trace_record_bytes": 64,
                "strict_single_thread": True,
                "cores": 1,
                "threads": 1,
                "core_id": 7,
                "thread_id": 0,
                "register_map": register_map,
            },
            {"event": "ROI_BEGIN", "cpu_instruction_index": 0, "core_id": 7, "thread_id": 0},
            {
                "event": "PIM_GEMV_BEGIN",
                "cpu_instruction_index": 1,
                "core_id": 7,
                "thread_id": 0,
                "invocation_id": 9,
                "matrix_va": 0x200000,
                "vector_va": 0x300000,
                "result_va": 0x400000,
                "m": 37,
                "k": 65,
                "ldm_elements": 64,
                "accumulator_pairs": 2,
                "beta": 0,
                "result_dtype": result_dtype,
            },
            {
                "event": "PIM_GEMV_END",
                "cpu_instruction_index": end_index,
                "core_id": 7,
                "thread_id": 0,
                "invocation_id": 9,
            },
            {"event": "ROI_END", "cpu_instruction_index": 3, "core_id": 7, "thread_id": 0},
            {
                "event": "TRACE_SUMMARY",
                "cpu_instructions": 3,
                "suppressed_reference_instructions": 100,
                "single_thread_violations": violations,
                "core_migrations": 0,
            },
        ]
        path.write_text("\n".join(json.dumps(x) for x in records) + "\n", encoding="utf-8")

    def test_interleaves_cpu_and_retargeted_pim_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cpu = root / "cpu.trace"
            cpu.write_bytes(
                cpu_record(0x1000, dst=(108,))
                + cpu_record(0x1004, src=(108,), dst=(109,), load=0x500123)
                + cpu_record(0x1008, src=(109,))
            )
            sidecar = root / "markers.jsonl"
            self.sidecar(sidecar)
            records = build_mixed_trace(cpu, sidecar)
            self.assertEqual(records[0]["schema"], MIXED_SCHEMA)
            events = records[2:]
            self.assertEqual(events[0]["event"], "CPU_INSTR")
            first_pim = next(x for x in events if x["event"] == "PIM_OP")
            self.assertEqual(first_pim["matrix_va"], 0x200000)
            self.assertEqual(first_pim["vector_va"], 0x300000)
            self.assertEqual(first_pim["matrix_column_stride_bytes"], 128)
            self.assertEqual(first_pim["source_registers"], [64, 65])
            self.assertEqual(first_pim["address_source_registers"], [108, 109, 110])
            pim = [x for x in events if x["event"] == "PIM_OP"]
            self.assertEqual(len(pim), 6)
            self.assertEqual([x["event_seq"] for x in events], list(range(len(events))))
            self.assertEqual(sum(x["event"] == "CPU_INSTR" for x in events), 3)
            pages = {
                segment["va_base"] // 4096
                for segment in records[1]["segments"]
            }
            self.assertIn(0x500123 // 4096, pages)

    def test_rejects_reference_leak(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cpu = root / "cpu.trace"
            cpu.write_bytes(cpu_record(1) + cpu_record(2) + cpu_record(3))
            sidecar = root / "markers.jsonl"
            self.sidecar(sidecar, end_index=2)
            with self.assertRaisesRegex(ValueError, "reference instructions leaked"):
                build_mixed_trace(cpu, sidecar)

    def test_fp32_result_policy_stores_zmm_pairs_without_bf16_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cpu = root / "cpu.trace"
            cpu.write_bytes(cpu_record(1) + cpu_record(2) + cpu_record(3))
            sidecar = root / "markers.jsonl"
            self.sidecar(sidecar, result_dtype="fp32")
            records = build_mixed_trace(cpu, sidecar)
            support = [x for x in records[2:] if x["event"] == "CPU_OP"]
            self.assertFalse(any(x["operation"] == "VCVTNE2PS2BF16" for x in support))
            stores = [x for x in support if x["operation"] == "VMOVUPS"]
            self.assertEqual(len(stores), 5)
            self.assertEqual([x["memory_bytes"] for x in stores], [64, 64, 64, 64, 4])
            self.assertEqual(stores[0]["result_va"], 0x400000)
            self.assertEqual(stores[-1]["result_va"], 0x400100)

    def test_rejects_multithread_activity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cpu = root / "cpu.trace"
            cpu.write_bytes(cpu_record(1) + cpu_record(2) + cpu_record(3))
            sidecar = root / "markers.jsonl"
            self.sidecar(sidecar, violations=1)
            with self.assertRaisesRegex(ValueError, "non-owner"):
                build_mixed_trace(cpu, sidecar)

    def test_scan_and_streaming_writer_match_in_memory_counts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cpu = root / "cpu.trace"
            cpu.write_bytes(cpu_record(1) + cpu_record(2) + cpu_record(3))
            sidecar = root / "markers.jsonl"
            self.sidecar(sidecar, result_dtype="fp32")
            records = build_mixed_trace(cpu, sidecar)
            scan = scan_mixed_trace(cpu, sidecar)
            events = records[2:]
            self.assertEqual(scan["total_instructions"], len(events))
            self.assertEqual(scan["cpu_instructions"], 3)
            self.assertEqual(scan["pim_invocations"], 1)
            output = root / "mixed.jsonl"
            written = write_mixed_trace(cpu, sidecar, output)
            streamed = [json.loads(line) for line in output.read_text().splitlines()]
            self.assertEqual(written["total_instructions"], len(events))
            self.assertEqual(streamed, records)


if __name__ == "__main__":
    unittest.main()
