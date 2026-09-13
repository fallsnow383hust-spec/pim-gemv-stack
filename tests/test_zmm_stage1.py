from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from pimstack.bf16 import bf16_to_fp32, fp32_to_bf16
from pimstack.isa import (cvtne2ps_bf16, execute_instruction_reference, expand_pim_addresses,
                         hardware_view, instruction_records, zmm_pair)
from pimstack.model import GemvProblem, HardwareContext
from pimstack.pipeline import generate_trace_bundle
from pimstack.plan import compile_plan
from pimstack.runtime import PIMRuntime, allocate_runtime_buffers, dense_reference_from_storage
from pimstack.trace import read_trace
from pimstack.validation import validate_trace


class ZmmStage1Tests(unittest.TestCase):
    def runtime(self, m=37, k=161, r=4, beta=0.0, seed=51):
        rng = np.random.default_rng(seed)
        problem, hw = GemvProblem(m, k, beta=beta), HardwareContext(pacc_registers=r)
        buffers = allocate_runtime_buffers(problem, hw,
            matrix=rng.normal(0, .25, (m, k)).astype(np.float32),
            vector=rng.normal(0, .25, m).astype(np.float32),
            result=rng.normal(0, .25, k).astype(np.float32))
        return PIMRuntime(compile_plan(problem, hw), buffers)

    def test_zmm_pair_capacity_and_reserved_scratch(self):
        self.assertEqual(zmm_pair(14), ("zmm28", "zmm29"))
        for r in (0, 16, 32):
            with self.assertRaises(ValueError):
                compile_plan(GemvProblem(32, 32), HardwareContext(pacc_registers=r))

    def test_each_pim_has_two_source_versions_one_retirement(self):
        events = list(instruction_records(self.runtime()))
        pim = [e for e in events if e["event"] == "PIM_OP"]
        self.assertEqual(len(pim), 12)
        self.assertEqual(pim[0]["destination_registers"], ["zmm0", "zmm1"])
        self.assertEqual([d["predecessor_event_seq"] for d in pim[0]["register_dependencies"]], [0, 1])
        self.assertEqual([d["predecessor_event_seq"] for d in pim[4]["register_dependencies"]], [8, 8])
        self.assertTrue(all(e["rob_entries"] == 1 and len(e["destination_registers"]) == 2 for e in pim))
        self.assertEqual(len({e["pc"] for e in pim}), 4)

    def test_zmm_pair_emulator_matches_logical_model_beta_tail_and_groups(self):
        for beta in (0.0, 1.0):
            for r in (1, 2, 4, 8):
                rt = self.runtime(beta=beta, r=r)
                expected = dense_reference_from_storage(rt.buffers)
                actual = execute_instruction_reference(rt)
                np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))

    def test_independent_element_oracle_and_lane_order(self):
        # Integer-valued BF16 inputs keep all sums exactly representable;
        # compare against scalar logical indexing, not the tiled BLAS path.
        rt = self.runtime(m=65, k=35, beta=1)
        a = ((np.arange(65 * 35).reshape(65, 35) % 7) - 3).astype(np.float32)
        x = ((np.arange(65) % 3) - 1).astype(np.float32)
        rt.buffers.matrix.data[:65, :35] = fp32_to_bf16(a)
        rt.buffers.vector[:65] = fp32_to_bf16(x)
        rt.buffers.result[:35] = fp32_to_bf16(np.arange(35, dtype=np.float32))
        expected = [j + sum(int(x[i]) * int(a[i, j]) for i in range(65)) for j in range(35)]
        np.testing.assert_array_equal(execute_instruction_reference(rt), np.array(expected, dtype=np.float32))
        records = list(instruction_records(rt))
        for e in records:
            if e["operation"] == "VCVTNE2PS2BF16":
                e["source_registers"].reverse()
        self.assertFalse(np.array_equal(execute_instruction_reference(rt, records), expected))

    def test_fp32_partial_is_not_rounded_to_bf16_after_each_tile(self):
        rt = self.runtime(m=96, k=32)
        rt.buffers.matrix.data.fill(0)
        rt.buffers.vector[:] = fp32_to_bf16(np.ones(96, dtype=np.float32))
        rt.buffers.matrix.data[0, :32] = fp32_to_bf16(np.ones(32, dtype=np.float32))
        rt.buffers.matrix.data[32, :32] = fp32_to_bf16(np.full(32, 1/256, dtype=np.float32))
        rt.buffers.matrix.data[64, :32] = fp32_to_bf16(np.full(32, 1/256, dtype=np.float32))
        # Rounding 1+1/256 per tile would give 1, but FP32 accumulation gives 1+1/128.
        np.testing.assert_array_equal(execute_instruction_reference(rt), np.full(32, 1+1/128, dtype=np.float32))

    def test_tail_suppresses_inactive_columns_but_reads_padded_m(self):
        rt = self.runtime(m=37, k=33)
        e = [e for e in instruction_records(rt) if e["event"] == "PIM_OP"][-1]
        segments = expand_pim_addresses(hardware_view(e))
        self.assertEqual(e["valid_m"], 5)
        self.assertEqual(len(segments), 2)
        self.assertEqual([s["length"] for s in segments], [64, 64])

    def test_nan_inf_and_intel_conversion_denormals(self):
        bits = np.array([0x7f800001, 0x7fffffff, 0x7f800000, 0xff800000, 1, 0x80000001], dtype=np.uint32)
        out = cvtne2ps_bf16(bits.view(np.float32))
        self.assertTrue(np.isnan(bf16_to_fp32(out[:2])).all())
        self.assertEqual(list(out[2:]), [0x7f80, 0xff80, 0, 0x8000])

    def test_validator_rejects_corrupt_address_dependency_lane_order_and_order(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = generate_trace_bundle(m=37, k=65, output=Path(directory)/"t.jsonl", check=True, pacc_registers=2)
            trace = read_trace(bundle.trace)
            self.assertEqual(validate_trace(trace)["compute_slice_instructions"], 18)
            corrupted = deepcopy(trace)
            corrupted.operations[0]["matrix_va"] += 2
            with self.assertRaisesRegex(ValueError, "matrix base"):
                validate_trace(corrupted)
            corrupted = deepcopy(trace)
            corrupted.operations[0]["register_dependencies"][1]["predecessor_event_seq"] = 0
            with self.assertRaisesRegex(ValueError, "RAW"):
                validate_trace(corrupted)
            corrupted = deepcopy(trace)
            conv = next(e for e in corrupted.events if e["operation"] == "VCVTNE2PS2BF16")
            conv["source_registers"].reverse()
            conv["register_dependencies"].reverse()
            with self.assertRaisesRegex(ValueError, "lane order"):
                validate_trace(corrupted)
            corrupted = deepcopy(trace)
            corrupted.events[0], corrupted.events[1] = corrupted.events[1], corrupted.events[0]
            with self.assertRaisesRegex(ValueError, "sequence"):
                validate_trace(corrupted)


if __name__ == "__main__":
    unittest.main()
