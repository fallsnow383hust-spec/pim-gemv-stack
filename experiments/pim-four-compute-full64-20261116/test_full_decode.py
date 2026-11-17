import io
import json
from pathlib import Path
import unittest

from full_decode import ROOT, full_capture_plan, jobs, metadata, normalize_rows, trace_header, vm_inventory
from stream_native import Normalizer


class FullDecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        evidence = ROOT / "reports/qwen32b-timing-input-v4/qwen32b-first-v1"
        cls.markers = [json.loads(line) for line in (evidence / "markers.jsonl").read_bytes().splitlines()]
        cls.inventory = json.loads((evidence / "inventory.json").read_bytes())
        cls.workload = json.loads((evidence / "workload.json").read_bytes())
        cls.contract = json.loads((ROOT / "reports/qwen32b-capture-20261102/input-contract.json").read_bytes())

    def test_full_plan_covers_all_layers_and_three_warmups(self):
        plan, calls, ends = metadata(self.markers, self.inventory, self.workload, self.contract,
                                     require_full=False)
        proposed = jobs(plan)
        self.assertEqual([job["warmup"] for job in proposed], ["layer1", "layer4", "token1"])
        self.assertTrue(all(job["measurement_layers"] == 64 and job["expected_pim"] == 31234560
                            and job["end"] == plan["source_total"] for job in proposed))
        self.assertEqual(proposed[-1]["warmup_begin"], 0)
        self.assertEqual(len(calls), len(ends))
        capture = full_capture_plan(plan)
        argv = capture["capture_argv"]
        self.assertEqual(argv[argv.index("-sample_layers") + 1], "0")
        self.assertFalse(capture["selected_only"])
        self.assertFalse(capture["standalone_launch"])

    def test_selected_input_is_rejected_even_with_complete_markers(self):
        with self.assertRaisesRegex(ValueError, "unfiltered contiguous capture"):
            metadata(self.markers, self.inventory, self.workload, self.contract, require_full=True)

    def test_selected_record_count_cannot_claim_to_be_full(self):
        inventory = dict(self.inventory, sample_layers=0)
        with self.assertRaisesRegex(ValueError, "unfiltered contiguous capture"):
            metadata(self.markers, inventory, self.workload, self.contract, require_full=True)

    @staticmethod
    def cpu(seq):
        return {"event": "CPU_INSTR", "seq": seq, "cpu_instruction_index": seq,
                "pc": 4096, "cpu_opcode": "NOP", "is_branch": False, "branch_taken": False,
                "memory_accesses": [], "source_memory": [], "destination_memory": [],
                "source_registers": [11, 13], "destination_registers": [12],
                "address_source_registers": [13]}

    def test_stream_header_carries_the_capture_instruction_pages(self):
        plan, calls, _ = metadata(self.markers, self.inventory, self.workload, self.contract, require_full=False)
        vm = vm_inventory(self.inventory, calls)
        header = trace_header(plan, self.inventory, vm, jobs(plan)[-1], [Path("full.zst")])
        self.assertEqual(len(header["instruction_pages"]), 166)
        self.assertEqual({(1, pc // 4096 * 4096) for pc in self.inventory["pcs"]},
                         {tuple(row) for row in header["instruction_pages"]})
        self.assertEqual(sum(s["length"] // 4096 for s in vm["segments"]), 15652692)
        self.assertEqual(header["measurement_begin_event_seq"], plan["full"]["begin"])

    def test_routing_and_actual_pc_are_checked(self):
        with self.assertRaisesRegex(ValueError, "capture routing note"):
            metadata(self.markers, self.inventory, self.workload, self.contract, require_full=False, routing={})
        with self.assertRaisesRegex(ValueError, "instruction PC outside"):
            self.normalize([self.cpu(n) for n in range(3)], code_pages={2})

    def normalize(self, rows, **options):
        job = {"warmup_begin": 0, "begin": 1, "end": 3, "expected_pim": 0}
        stream = io.BytesIO(b"".join(json.dumps(row, separators=(",", ":")).encode() + b"\n" for row in rows))
        output = []
        counts = normalize_rows(stream, output.append, Normalizer({"11": 1, "12": 2, "13": 3}),
                                job, {"source_total": 3, "register_names": {}}, [], [],
                                {"segments": [{"va_base": 4096, "length": 4096}]}, **options)
        return counts, [json.loads(row) for row in output]

    def test_contiguous_normalization_preserves_dependency_and_roi(self):
        counts, output = self.normalize([self.cpu(index) for index in range(3)])
        self.assertEqual(counts, {"warm_cpu": 1, "warm_pim": 0, "measured_cpu": 2, "measured_pim": 0})
        self.assertEqual([row["event_seq"] for row in output], [0, 1, 2])
        self.assertEqual(output[0]["source_registers"], [1])
        self.assertEqual(output[0]["address_source_registers"], [3])
        self.assertEqual(output[0]["destination_registers"], [2])

    def test_gap_in_stream_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing or reordered"):
            self.normalize([self.cpu(0), self.cpu(2)])

    def test_truncated_stream_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "incomplete full-model"):
            self.normalize([self.cpu(0), self.cpu(1)])

    def test_filtered_control_frame_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "filtered/misordered"):
            self.normalize([{"event": "SAMPLE_SEGMENT", "seq": 0, "keep": False}])

    def test_listed_page_inventory_is_enforced(self):
        rows = [self.cpu(index) for index in range(3)]
        rows[1].update(memory_accesses=[{"va": 8192, "bytes": 8, "write": False}], source_memory=[8192])
        with self.assertRaisesRegex(ValueError, "unlisted page"):
            self.normalize(rows)

    def test_full_profile_conserves_buffers_and_keeps_mmu_8_16(self):
        profile = json.loads((ROOT / "configs/champsim_pipeline_4level_itlb_4compute.json").read_bytes())
        backend = profile["pim"]["bounded_backend"]
        self.assertEqual(backend["groups"] * backend["compute_slots_per_group"], 4)
        self.assertEqual(backend["groups"] * backend["queue_per_group"], 32)
        self.assertEqual(backend["groups"] * backend["result_slots_per_group"], 4)
        self.assertEqual(backend["return_lanes"], 2)
        cfg = dict(line.split() for line in (ROOT / "configs/champsim_mmu_4level_itlb_8_16.cfg").read_text().splitlines())
        self.assertEqual((cfg["l1_mshrs"], cfg["stlb_mshrs"]), ("8", "16"))


if __name__ == "__main__":
    unittest.main()
