from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from pimstack.mmu_stage2 import export_replay, native_config
from pimstack.model import GemvProblem, HardwareContext, PagePolicy
from pimstack.plan import compile_plan
from pimstack.runtime import PIMRuntime, allocate_runtime_buffers
from pimstack.trace import write_trace


class Stage2TransportTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads((Path(__file__).resolve().parents[1] / "configs/xeon6_mmu_baseline.json").read_text())

    def test_config_values_are_exported_not_silently_defaulted(self):
        c = native_config(self.profile)
        self.assertEqual((c["l1_entries"], c["stlb_entries"], c["ptw_queue_entries"],
                          c["walkers"], c["memory_latency"]), (64, 1536, 4, 4, 50))
        self.profile["stage2_timing"]["memory"]["read_latency_cycles"] = 73
        self.profile["l1_dtlb"]["mshrs"] = 2
        c = native_config(self.profile)
        self.assertEqual((c["memory_latency"], c["l1_mshrs"]), (73, 2))

    def test_unsupported_semantics_rejected(self):
        for section, key, value in (("page_table", "levels", 5), ("replacement", "baseline", "pseudo-LRU"),
                ("stage2_timing", "miss_allocations_per_level_per_cycle", 2), ("l1_dtlb", "latency_cycles", 0)):
            p = deepcopy(self.profile)
            p[section][key] = value
            with self.assertRaises(ValueError):
                native_config(p)

    def test_tail_requests_have_independent_pc_mapping(self):
        problem, hw = GemvProblem(37, 65, beta=1.0), HardwareContext(pacc_registers=1)
        runtime = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            trace = write_trace(runtime, root / "trace.jsonl")
            oracle = export_replay(trace, root / "requests.txt", root / "explain.jsonl")
            self.assertEqual(len(oracle), 144)  # 130 matrix + 6 vector + 5 CPU loads + 3 stores.
            records = [json.loads(line) for line in (root / "explain.jsonl").read_text().splitlines()]
            self.assertEqual(sum(r["operand"] == "matrix" for r in records), 130)
            matrix = [r for r in records if r["operand"] == "matrix"]
            self.assertEqual(matrix[1]["va"] - matrix[0]["va"], 128)  # LDM=64 BF16.
            requests = [line.split() for line in (root / "requests.txt").read_text().splitlines() if line.startswith("R ")]
            self.assertTrue(all(len(r) == 6 for r in requests))  # no PC/mb/kb/page-size/PA oracle in MMU input.
            self.assertEqual(sum(int(r[5]) for r in requests), 3)
            self.assertEqual({r["pc"] for r in matrix}, {0x401000})

    def test_huge_policy_changes_maps_not_demand_shape(self):
        request_streams = []
        for policy, expected_shift in ((PagePolicy.BASE_4K, 12), (PagePolicy.HUGE_2M, 21), (PagePolicy.GIGA_1G, 30)):
            problem, hw = GemvProblem(37, 65), HardwareContext()
            runtime = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True), page_policy=policy)
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                trace = write_trace(runtime, root / "trace.jsonl")
                oracle = export_replay(trace, root / "requests.txt", root / "explain.jsonl")
                self.assertEqual({r["page_shift"] for r in oracle.values()}, {expected_shift})
                request_streams.append(len(oracle))
        self.assertEqual(len(set(request_streams)), 1)


if __name__ == "__main__":
    unittest.main()
