from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from pimstack.assembly import assembly_text
from pimstack.bf16 import bf16_to_fp32, fp32_to_bf16
from pimstack.cpu_backend import cpu_gemm_from_packed, cpu_gemm_from_row_major
from pimstack.model import (
    GemvProblem,
    HardwareContext,
    PagePolicy,
    TileOrder,
    WeightLayout,
)
from pimstack.packing import pack_weights, store_row_major_weights, unpack_weights
from pimstack.pipeline import generate_trace_bundle, generate_trace_suite
from pimstack.plan import compile_plan
from pimstack.prefetch import DemandOnlyPrefetcher, PIMWindowPrefetcher
from pimstack.runtime import PIMRuntime, allocate_runtime_buffers
from pimstack.simulator import TranslationSimulator
from pimstack.trace import read_trace
from pimstack.vm import PAGE_1G, PAGE_2M, PAGE_4K


class Bf16AndPackingTests(unittest.TestCase):
    def test_round_trip_has_bf16_precision(self) -> None:
        values = np.array([0.0, 1.0, -2.5, 3.1415926, 1e-3], dtype=np.float32)
        restored = bf16_to_fp32(fp32_to_bf16(values))
        np.testing.assert_allclose(restored, values, rtol=8e-3, atol=1e-5)

    def test_packing_is_tile_major_and_row_major_inside_each_tile(self) -> None:
        source = np.arange(35 * 34, dtype=np.float32).reshape(35, 34)
        packed = pack_weights(source)
        self.assertEqual(packed.data.shape, (2, 2, 32, 32))
        self.assertEqual(packed.host_va % PAGE_4K, 0)
        self.assertEqual(packed.tile_host_va(0, 1) - packed.host_va, 2048)
        self.assertEqual(packed.tile_host_va(1, 0) - packed.host_va, 4096)
        self.assertEqual(packed.element_host_va(1, 2) - packed.host_va, (1 * 32 + 2) * 2)
        self.assertTrue(np.all(packed.data[1, 1, 3:, :] == 0))
        self.assertTrue(np.all(packed.data[1, 1, :, 2:] == 0))
        np.testing.assert_array_equal(unpack_weights(packed), fp32_to_bf16(source))

    def test_cpu_gemm_reads_the_same_packed_weight_buffer(self) -> None:
        rng = np.random.default_rng(17)
        weights = rng.normal(size=(67, 79)).astype(np.float32) * 0.1
        activations = rng.normal(size=(3, 79)).astype(np.float32) * 0.1
        packed = pack_weights(weights)
        actual = cpu_gemm_from_packed(activations, packed)
        dense_bf16 = bf16_to_fp32(fp32_to_bf16(weights))
        x_bf16 = bf16_to_fp32(fp32_to_bf16(activations))
        expected = bf16_to_fp32(fp32_to_bf16(x_bf16 @ dense_bf16.T))
        np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))

    def test_row_major_keeps_rows_and_publishes_a_padded_lda(self) -> None:
        source = np.arange(35 * 65, dtype=np.float32).reshape(35, 65)
        hw = HardwareContext(weight_layout=WeightLayout.ROW_MAJOR)
        stored = store_row_major_weights(source, hw)
        self.assertEqual(stored.data.shape, (35, 96))
        self.assertEqual(stored.lda_elements, 96)
        self.assertEqual(stored.lda_bytes, 192)
        self.assertEqual(stored.element_host_va(1, 0) - stored.host_va, 192)
        self.assertEqual(stored.tile_host_va(0, 1) - stored.host_va, 64)
        self.assertEqual(stored.lane_host_va(0, 0, 1) - stored.host_va, 192)
        np.testing.assert_array_equal(stored.data[:, :65], fp32_to_bf16(source))
        self.assertTrue(np.all(stored.data[:, 65:] == 0))

    def test_cpu_gemm_can_read_standard_row_major_storage(self) -> None:
        rng = np.random.default_rng(19)
        source = rng.normal(size=(37, 65)).astype(np.float32) * 0.1
        activations = rng.normal(size=(2, 65)).astype(np.float32) * 0.1
        hw = HardwareContext(weight_layout=WeightLayout.ROW_MAJOR)
        stored = store_row_major_weights(source, hw)
        actual = cpu_gemm_from_row_major(activations, stored)
        dense_bf16 = bf16_to_fp32(fp32_to_bf16(source))
        x_bf16 = bf16_to_fp32(fp32_to_bf16(activations))
        expected = bf16_to_fp32(fp32_to_bf16(x_bf16 @ dense_bf16.T))
        np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))


class LoweringAndRuntimeTests(unittest.TestCase):
    def test_plan_has_one_m_major_order_and_unambiguous_tail_config(self) -> None:
        problem = GemvProblem(37, 65)
        plan = compile_plan(problem)
        self.assertEqual(plan.tile_order, TileOrder.M_MAJOR)
        self.assertEqual(plan.instruction_count, 6)
        self.assertEqual(
            [(op.mb, op.kb) for op in plan.operations],
            [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)],
        )
        self.assertEqual({plan.static_pc}, {0x401000})
        for op in plan.operations:
            cfg = plan.configs[op.cfg_id]
            self.assertEqual(cfg.valid_rows, 5 if op.mb == 1 else 32)
            self.assertEqual(cfg.valid_cols, 1 if op.kb == 2 else 32)

    def test_pim_gemv_matches_cpu_backend_using_the_same_packed_weights(self) -> None:
        rng = np.random.default_rng(11)
        problem = GemvProblem(67, 79)
        weights = rng.normal(size=(67, 79)).astype(np.float32) * 0.1
        vector = rng.normal(size=79).astype(np.float32) * 0.1
        plan = compile_plan(problem)
        buffers = allocate_runtime_buffers(problem, plan.hardware, weights=weights, vector=vector)
        expected = cpu_gemm_from_packed(vector, buffers.weights)
        actual = PIMRuntime(plan, buffers).execute_reference()
        np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))

    def test_pim_ops_commit_pacc_and_result_is_a_separate_store(self) -> None:
        problem = GemvProblem(37, 65)
        plan = compile_plan(problem)
        buffers = allocate_runtime_buffers(problem, plan.hardware, trace_only=True)
        runtime = PIMRuntime(plan, buffers, page_policy=PagePolicy.BASE_4K)
        operations = list(runtime.iter_operations())
        self.assertEqual(
            [op.address_derivation["matrix"]["offset"] for op in operations],
            [0, 2048, 4096, 6144, 8192, 10240],
        )
        self.assertEqual(
            [op.address_derivation["vector"]["offset"] for op in operations],
            [0, 64, 128, 0, 64, 128],
        )
        self.assertEqual(
            [[fp.operand for fp in op.footprints] for op in operations],
            [["matrix", "vector"]] * 6,
        )
        self.assertEqual({op.pc for op in operations}, {0x401000})
        self.assertEqual({op.destination_register for op in operations}, {"PACC0"})
        self.assertTrue(all(not hasattr(op, "result_va") for op in operations))
        events = list(runtime.iter_events())
        self.assertEqual(
            [getattr(event, "operation", "PIM_GEMV_ACC") for event in events],
            [
                "PACC_ZERO",
                "PIM_GEMV_ACC",
                "PIM_GEMV_ACC",
                "PIM_GEMV_ACC",
                "PACC_STORE_BF16",
                "PACC_ZERO",
                "PIM_GEMV_ACC",
                "PIM_GEMV_ACC",
                "PIM_GEMV_ACC",
                "PACC_STORE_BF16",
            ],
        )
        stores = [event for event in events if getattr(event, "operation", "") == "PACC_STORE_BF16"]
        self.assertEqual([event.footprints[0].length for event in stores], [64, 10])

    def test_beta_one_loads_result_into_pacc_before_each_k_loop(self) -> None:
        problem = GemvProblem(37, 65, beta=1.0)
        plan = compile_plan(problem)
        buffers = allocate_runtime_buffers(problem, plan.hardware, trace_only=True)
        events = list(PIMRuntime(plan, buffers).iter_events())
        loads = [event for event in events if getattr(event, "operation", "") == "PACC_LOAD_BF16"]
        stores = [event for event in events if getattr(event, "operation", "") == "PACC_STORE_BF16"]
        self.assertEqual(len(loads), 2)
        self.assertEqual(len(stores), 2)
        self.assertEqual([event.footprints[0].access for event in loads], ["R", "R"])
        self.assertEqual([event.footprints[0].access for event in stores], ["W", "W"])

    def test_row_major_isa_base_expands_to_strided_pu_lane_footprints(self) -> None:
        problem = GemvProblem(37, 65)
        hw = HardwareContext(weight_layout=WeightLayout.ROW_MAJOR)
        plan = compile_plan(problem, hw)
        buffers = allocate_runtime_buffers(problem, hw, trace_only=True)
        operations = list(PIMRuntime(plan, buffers).iter_operations())
        self.assertEqual(
            [op.address_derivation["matrix"]["offset"] for op in operations],
            [0, 64, 128, 6144, 6208, 6272],
        )
        self.assertEqual([op.matrix_row_stride_bytes for op in operations], [192] * 6)
        self.assertEqual([len(op.pu_lanes) for op in operations], [32, 32, 32, 5, 5, 5])
        self.assertEqual(
            [sum(fp.operand == "matrix" for fp in op.footprints) for op in operations],
            [32, 32, 32, 5, 5, 5],
        )
        self.assertEqual(operations[0].pu_lanes[1].matrix_va - operations[0].matrix_va, 192)
        self.assertEqual(operations[2].pu_lanes[0].valid_bytes, 2)

    def test_both_layouts_execute_the_same_lowering_result(self) -> None:
        rng = np.random.default_rng(23)
        problem = GemvProblem(37, 65)
        weights = rng.normal(size=(37, 65)).astype(np.float32) * 0.1
        vector = rng.normal(size=65).astype(np.float32) * 0.1
        results = []
        matrix_bytes = []
        for layout in WeightLayout:
            hw = HardwareContext(weight_layout=layout)
            plan = compile_plan(problem, hw)
            buffers = allocate_runtime_buffers(
                problem, hw, weights=weights, vector=vector
            )
            runtime = PIMRuntime(plan, buffers)
            matrix_bytes.append(
                sum(
                    fp.length
                    for op in runtime.iter_operations()
                    for fp in op.footprints
                    if fp.operand == "matrix"
                )
            )
            results.append(runtime.execute_reference())
        np.testing.assert_array_equal(results[0].view(np.uint32), results[1].view(np.uint32))
        self.assertEqual(matrix_bytes, [7104, 7104])

    def test_pseudo_assembly_maps_one_to_one_to_dynamic_trace(self) -> None:
        problem = GemvProblem(37, 65)
        plan = compile_plan(problem)
        buffers = allocate_runtime_buffers(problem, plan.hardware, trace_only=True)
        runtime = PIMRuntime(plan, buffers)
        text = assembly_text(runtime)
        dynamic = [line for line in text.splitlines() if line.startswith("[E")]
        self.assertEqual(len(dynamic), plan.architectural_instruction_count)
        pim_dynamic = [line for line in dynamic if "/P" in line]
        for operation, line in zip(runtime.iter_operations(), pim_dynamic):
            self.assertIn(f"P{operation.seq:06d}", line)
            self.assertIn(operation.asm, line)


class TraceBundleTests(unittest.TestCase):
    def test_page_policies_use_requested_terminal_page_table_levels(self) -> None:
        expected = {
            PagePolicy.BASE_4K: (PAGE_4K, "PT"),
            PagePolicy.HUGE_2M: (PAGE_2M, "PD"),
            PagePolicy.GIGA_1G: (PAGE_1G, "PDP"),
        }
        for policy, (page_size, terminal) in expected.items():
            problem = GemvProblem(64, 64)
            plan = compile_plan(problem)
            buffers = allocate_runtime_buffers(problem, plan.hardware, trace_only=True)
            runtime = PIMRuntime(plan, buffers, page_policy=policy)
            first_page = next(runtime.iter_operations()).footprints[0].pages[0]
            self.assertEqual(first_page["page_size"], page_size)
            self.assertEqual(first_page["page_table"]["terminal_level"], terminal)

    def test_bundle_contains_trace_assembly_csv_explanation_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            trace_path = Path(directory) / "shape.jsonl"
            bundle = generate_trace_bundle(m=37, k=65, output=trace_path, check=True)
            for path in (
                bundle.trace,
                bundle.assembly,
                bundle.pc_map_csv,
                bundle.accesses_csv,
                bundle.explanation,
                bundle.manifest,
            ):
                self.assertTrue(path.exists(), path)
            trace = read_trace(bundle.trace)
            self.assertEqual(trace.header["schema"], "pim-gemv-trace-v5")
            self.assertEqual(trace.plan["schema"], "PIMPlan-v5")
            self.assertEqual(len(trace.operations), 6)
            self.assertEqual(len(trace.arch_operations), 4)
            self.assertEqual(len(trace.events), 10)
            self.assertIn("asm", trace.operations[0])
            self.assertEqual(trace.operations[0]["destination_register"], "PACC0")
            self.assertNotIn("result_va", trace.operations[0])
            self.assertIn("pages", trace.operations[0]["footprints"][0])
            with bundle.pc_map_csv.open(encoding="utf-8") as handle:
                pc_rows = list(csv.DictReader(handle))
            self.assertEqual(len(pc_rows), 10)
            pim_rows = [row for row in pc_rows if row["event"] == "PIM_OP"]
            self.assertEqual({row["pc"] for row in pim_rows}, {"0x401000"})
            self.assertEqual(pim_rows[0]["active_matrix_values"], "W[0:32,0:32]")
            self.assertEqual(pim_rows[0]["vector_32bf16_block"], "x_pad[0:32]")
            self.assertEqual(pim_rows[0]["active_vector_values"], "x[0:32]")
            self.assertEqual(pim_rows[-1]["active_matrix_values"], "W[32:37,64:65]")
            self.assertEqual(
                pim_rows[-1]["nominal_matrix_tile"], "W_tile[32:64,64:96]"
            )
            self.assertEqual(pim_rows[-1]["vector_32bf16_block"], "x_pad[64:96]")
            self.assertTrue(all(not row["result_va"] for row in pim_rows))
            store_rows = [row for row in pc_rows if row["operation"] == "PACC_STORE_BF16"]
            self.assertEqual(len(store_rows), 2)
            self.assertTrue(all(row["result_va"] for row in store_rows))
            explanation = json.loads(bundle.explanation.read_text(encoding="utf-8"))
            self.assertEqual(explanation["lowering"]["pim_instructions"], 6)
            self.assertFalse(
                explanation["lowering"]["pc_model"]["pc_identifies_tile"]
            )
            self.assertEqual(
                explanation["pc_operand_segment_deltas"]["0x401000:matrix"],
                {"2048": 5},
            )
            self.assertEqual(
                explanation["pc_operand_segment_deltas"]["0x401000:vector"],
                {"-128": 1, "64": 4},
            )

    def test_suite_generates_different_shapes_and_page_sizes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mmu = root / "mmu.json"
            mmu.write_text(json.dumps({"schema": "test-mmu", "levels": 4}), encoding="utf-8")
            config = root / "suite.json"
            config.write_text(
                json.dumps(
                    {
                        "output_dir": str(root / "out"),
                        "address_mode": "replay",
                        "mmu_profile": str(mmu),
                        "page_policies": ["4k", "2m"],
                        "weight_layouts": ["packed", "row-major"],
                        "workloads": [
                            {"name": "square", "m": 64, "k": 64},
                            {"name": "tail", "m": 35, "k": 47},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            result = generate_trace_suite(config)
            self.assertEqual(len(result["bundles"]), 8)
            self.assertEqual(
                {item["weight_layout"] for item in result["bundles"]},
                {"packed", "row-major"},
            )
            self.assertTrue(Path(result["manifest"]).exists())

    def test_existing_translation_replay_accepts_both_layouts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            demand_requests = {}
            for layout in WeightLayout:
                bundle = generate_trace_bundle(
                    m=37,
                    k=65,
                    output=Path(directory) / f"{layout.value}.jsonl",
                    weight_layout=layout,
                )
                trace = read_trace(bundle.trace)
                simulator = TranslationSimulator(trace)
                demand = simulator.run(DemandOnlyPrefetcher())
                window = simulator.run(PIMWindowPrefetcher(distance=1))
                self.assertEqual(demand.operations, 6)
                self.assertEqual(window.operations, 6)
                demand_requests[layout] = demand.demand_requests
            self.assertGreater(
                demand_requests[WeightLayout.ROW_MAJOR],
                demand_requests[WeightLayout.PACKED],
            )


if __name__ == "__main__":
    unittest.main()
