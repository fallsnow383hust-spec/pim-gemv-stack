from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from pimstack.bf16 import bf16_to_fp32, fp32_to_bf16
from pimstack.model import AddressMode, GemvProblem, HardwareContext, PagePolicy, Schedule
from pimstack.packing import pack_weights
from pimstack.plan import compile_plan
from pimstack.prefetch import DemandOnlyPrefetcher, PIMWindowPrefetcher
from pimstack.runtime import PIMRuntime, allocate_runtime_buffers, dense_reference_from_packed
from pimstack.simulator import TranslationSimulator
from pimstack.trace import read_trace, write_trace
from pimstack.vm import PAGE_1G, PAGE_2M, PAGE_4K


class Bf16Tests(unittest.TestCase):
    def test_round_trip_has_bf16_precision(self) -> None:
        values = np.array([0.0, 1.0, -2.5, 3.1415926, 1e-3], dtype=np.float32)
        restored = bf16_to_fp32(fp32_to_bf16(values))
        np.testing.assert_allclose(restored, values, rtol=8e-3, atol=1e-5)


class PlanAndPackingTests(unittest.TestCase):
    def test_plan_covers_same_tile_multiset_for_all_schedules(self) -> None:
        problem = GemvProblem(37, 65)
        tile_sets = []
        for schedule in Schedule:
            plan = compile_plan(problem, schedule=schedule, bos_group=2)
            self.assertEqual(plan.instruction_count, 6)
            tile_sets.append({(op.mb, op.kb) for op in plan.operations})
            for op in plan.operations:
                cfg = plan.configs[op.cfg_id]
                self.assertEqual(cfg.valid_rows, 1 if op.kb == 2 else 32)
                self.assertEqual(cfg.valid_cols, 5 if op.mb == 1 else 32)
        self.assertTrue(all(tile_sets[0] == item for item in tile_sets[1:]))

    def test_packer_zero_pads_tails(self) -> None:
        source = np.arange(35 * 34, dtype=np.float32).reshape(35, 34)
        packed = pack_weights(source)
        self.assertEqual(packed.data.shape, (2, 2, 32, 32))
        self.assertTrue(np.all(packed.data[1, 1, 3:, :] == 0))
        self.assertTrue(np.all(packed.data[1, 1, :, 2:] == 0))

    def test_all_schedules_match_packed_reference(self) -> None:
        rng = np.random.default_rng(11)
        m, k = 67, 79
        weights = rng.normal(size=(m, k)).astype(np.float32) * 0.1
        vector = rng.normal(size=k).astype(np.float32) * 0.1
        problem = GemvProblem(m, k)
        expected = None
        for schedule in Schedule:
            plan = compile_plan(problem, schedule=schedule, bos_group=2)
            buffers = allocate_runtime_buffers(problem, plan.hardware, weights=weights, vector=vector)
            golden = dense_reference_from_packed(buffers)
            actual = PIMRuntime(plan, buffers).execute_reference()
            np.testing.assert_array_equal(actual.view(np.uint32), golden.view(np.uint32))
            if expected is None:
                expected = actual
            else:
                np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))

    def test_beta_one_initializes_fp32_accumulator_from_bf16_result(self) -> None:
        rng = np.random.default_rng(19)
        problem = GemvProblem(35, 47, beta=1.0)
        plan = compile_plan(problem, schedule=Schedule.OUTPUT_STATIONARY)
        buffers = allocate_runtime_buffers(
            problem,
            plan.hardware,
            weights=rng.normal(size=(35, 47)).astype(np.float32) * 0.05,
            vector=rng.normal(size=47).astype(np.float32) * 0.05,
            result=rng.normal(size=35).astype(np.float32) * 0.05,
        )
        golden = dense_reference_from_packed(buffers)
        actual = PIMRuntime(plan, buffers).execute_reference()
        np.testing.assert_array_equal(actual.view(np.uint32), golden.view(np.uint32))


class TraceAndVmTests(unittest.TestCase):
    def _runtime(self, policy: PagePolicy, m: int = 1024, k: int = 1024) -> PIMRuntime:
        problem = GemvProblem(m, k)
        plan = compile_plan(problem, schedule=Schedule.BOUNDED_OUTPUT_STATIONARY)
        buffers = allocate_runtime_buffers(problem, plan.hardware, trace_only=True)
        return PIMRuntime(
            plan,
            buffers,
            page_policy=policy,
            address_mode=AddressMode.REPLAY,
        )

    def test_page_policies_are_replayed_with_requested_sizes(self) -> None:
        expected = {
            PagePolicy.BASE_4K: PAGE_4K,
            PagePolicy.HUGE_2M: PAGE_2M,
            PagePolicy.GIGA_1G: PAGE_1G,
        }
        for policy, page_size in expected.items():
            runtime = self._runtime(policy)
            sizes = {segment.page_size for segment in runtime.mapping_segments}
            self.assertEqual(sizes, {page_size})

        mixed = self._runtime(PagePolicy.MIXED)
        sizes_by_name = {}
        for segment in mixed.mapping_segments:
            sizes_by_name.setdefault(segment.allocation, set()).add(segment.page_size)
        self.assertIn(PAGE_2M, sizes_by_name["weights"])
        self.assertEqual(sizes_by_name["vector"], {PAGE_4K})
        self.assertEqual(sizes_by_name["result"], {PAGE_4K})

    def test_trace_round_trip_and_prefetch_reduces_stall(self) -> None:
        runtime = self._runtime(PagePolicy.BASE_4K, m=256, k=512)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.jsonl"
            write_trace(runtime, path)
            trace = read_trace(path)
            self.assertEqual(len(trace.operations), runtime.plan.instruction_count)
            self.assertTrue(all("host_va" in fp for fp in trace.operations[0]["footprints"]))
            simulator = TranslationSimulator(trace, tlb_entries=64, walk_latency=120, issue_gap=8)
            demand = simulator.run(DemandOnlyPrefetcher())
            pim = simulator.run(PIMWindowPrefetcher(distance=8))
            self.assertGreater(demand.translation_stall_cycles, 0)
            self.assertLess(pim.translation_stall_cycles, demand.translation_stall_cycles)
            self.assertGreater(pim.useful_prefetches, 0)


if __name__ == "__main__":
    unittest.main()
