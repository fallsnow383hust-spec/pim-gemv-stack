from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from pimstack.assembly import assembly_text
from pimstack.bf16 import bf16_to_fp32, fp32_to_bf16
from pimstack.cpu_backend import cpu_gemm_from_column_major
from pimstack.model import GemvProblem, HardwareContext, PagePolicy, TileOrder
from pimstack.pipeline import generate_trace_bundle, generate_trace_suite
from pimstack.plan import compile_plan
from pimstack.prefetch import DemandOnlyPrefetcher, PIMWindowPrefetcher
from pimstack.runtime import PIMRuntime, allocate_runtime_buffers
from pimstack.simulator import TranslationSimulator
from pimstack.storage import store_column_major_matrix
from pimstack.trace import read_trace
from pimstack.vm import PAGE_1G, PAGE_2M, PAGE_4K
from pimstack.isa import instruction_records


class Bf16AndStorageTests(unittest.TestCase):
    def test_round_trip_has_bf16_precision(self) -> None:
        values = np.array([0.0, 1.0, -2.5, 3.1415926, 1e-3], dtype=np.float32)
        restored = bf16_to_fp32(fp32_to_bf16(values))
        np.testing.assert_allclose(restored, values, rtol=8e-3, atol=1e-5)

    def test_column_major_pads_m_and_makes_each_pu_column_contiguous(self) -> None:
        source = np.arange(35 * 65, dtype=np.float32).reshape(35, 65)
        stored = store_column_major_matrix(source)
        self.assertEqual(stored.data.shape, (64, 96))
        self.assertTrue(stored.data.flags.f_contiguous)
        self.assertEqual(stored.ldm_elements, 64)
        self.assertEqual(stored.ldm_bytes, 128)
        self.assertEqual(stored.element_host_va(1, 0) - stored.host_va, 2)
        self.assertEqual(stored.element_host_va(0, 1) - stored.host_va, 128)
        self.assertEqual(stored.tile_host_va(0, 1) - stored.host_va, 4096)
        self.assertEqual(stored.pu_column_host_va(0, 0, 1) - stored.host_va, 128)
        np.testing.assert_array_equal(
            stored.data[:35, :65], fp32_to_bf16(source)
        )
        self.assertTrue(np.all(stored.data[35:, :] == 0))
        self.assertTrue(np.all(stored.data[:, 65:] == 0))

    def test_cpu_backend_computes_x_by_a_without_transpose(self) -> None:
        rng = np.random.default_rng(19)
        matrix = rng.normal(size=(37, 65)).astype(np.float32) * 0.1
        vectors = rng.normal(size=(2, 37)).astype(np.float32) * 0.1
        stored = store_column_major_matrix(matrix)
        actual = cpu_gemm_from_column_major(vectors, stored)
        a_bf16 = bf16_to_fp32(fp32_to_bf16(matrix))
        x_bf16 = bf16_to_fp32(fp32_to_bf16(vectors))
        expected = bf16_to_fp32(fp32_to_bf16(x_bf16 @ a_bf16))
        np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))


class LoweringAndRuntimeTests(unittest.TestCase):
    def test_plan_uses_finite_k_register_blocks_and_m_major_inside(self) -> None:
        problem = GemvProblem(37, 65)
        hw = HardwareContext(pacc_registers=2)
        plan = compile_plan(problem, hw)
        self.assertEqual(plan.tile_order, TileOrder.K_BLOCKED_M_MAJOR)
        self.assertEqual(plan.instruction_count, 6)
        self.assertEqual(plan.k_groups, 2)
        self.assertEqual(
            [(op.group, op.slot, op.mb, op.kb) for op in plan.operations],
            [
                (0, 0, 0, 0),
                (0, 1, 0, 1),
                (0, 0, 1, 0),
                (0, 1, 1, 1),
                (1, 0, 0, 2),
                (1, 0, 1, 2),
            ],
        )
        self.assertEqual(plan.static_pcs, (0x401000, 0x401008))
        for op in plan.operations:
            cfg = plan.configs[op.cfg_id]
            self.assertEqual(cfg.valid_m, 5 if op.mb == 1 else 32)
            self.assertEqual(cfg.valid_outputs, 1 if op.kb == 2 else 32)

    def test_pim_vmm_matches_column_major_cpu_backend(self) -> None:
        rng = np.random.default_rng(11)
        problem = GemvProblem(67, 79)
        matrix = rng.normal(size=(67, 79)).astype(np.float32) * 0.1
        vector = rng.normal(size=67).astype(np.float32) * 0.1
        hw = HardwareContext(pacc_registers=2)
        plan = compile_plan(problem, hw)
        buffers = allocate_runtime_buffers(
            problem, hw, matrix=matrix, vector=vector
        )
        expected = cpu_gemm_from_column_major(vector, buffers.matrix)
        actual = PIMRuntime(plan, buffers).execute_reference()
        np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))

    def test_column_addresses_registers_and_result_stores_are_explicit(self) -> None:
        problem = GemvProblem(37, 65)
        hw = HardwareContext(pacc_registers=2)
        plan = compile_plan(problem, hw)
        buffers = allocate_runtime_buffers(problem, hw, trace_only=True)
        runtime = PIMRuntime(plan, buffers, page_policy=PagePolicy.BASE_4K)
        operations = list(runtime.iter_operations())
        self.assertEqual(
            [op.address_derivation["matrix"]["offset"] for op in operations],
            [0, 4096, 64, 4160, 8192, 8256],
        )
        self.assertEqual(
            [op.address_derivation["vector"]["offset"] for op in operations],
            [0, 0, 64, 64, 0, 64],
        )
        self.assertEqual(
            [op.destination_register for op in operations],
            ["PACC0", "PACC1", "PACC0", "PACC1", "PACC0", "PACC0"],
        )
        self.assertEqual(
            [sum(fp.operand == "matrix" for fp in op.footprints) for op in operations],
            [32, 32, 32, 32, 1, 1],
        )
        self.assertTrue(all(op.footprints[-1].operand == "vector" for op in operations))
        self.assertTrue(all(not hasattr(op, "result_va") for op in operations))
        self.assertEqual(
            [op.raw_predecessor_event_seq for op in operations],
            [0, 1, 2, 3, 8, 9],
        )
        self.assertEqual(operations[0].active_slots_in_group, 2)
        self.assertEqual(operations[-1].active_slots_in_group, 1)
        self.assertEqual([op.matrix_column_stride_bytes for op in operations], [128] * 6)
        self.assertEqual(
            operations[0].pu_columns[1].matrix_va - operations[0].matrix_va,
            128,
        )
        self.assertEqual(operations[2].pu_columns[0].valid_bytes, 10)
        events = list(runtime.iter_events())
        self.assertEqual(len(events), plan.logical_event_count)
        stores = [
            event
            for event in events
            if getattr(event, "operation", "") == "PACC_STORE_BF16"
        ]
        self.assertEqual([event.footprints[0].length for event in stores], [64, 64, 2])
        self.assertEqual(
            [event.raw_predecessor_event_seq for event in stores],
            [4, 5, 10],
        )

    def test_beta_one_loads_each_output_once_and_stores_once(self) -> None:
        problem = GemvProblem(37, 65, beta=1.0)
        hw = HardwareContext(pacc_registers=2)
        plan = compile_plan(problem, hw)
        buffers = allocate_runtime_buffers(problem, hw, trace_only=True)
        events = list(PIMRuntime(plan, buffers).iter_events())
        loads = [
            event
            for event in events
            if getattr(event, "operation", "") == "PACC_LOAD_BF16"
        ]
        stores = [
            event
            for event in events
            if getattr(event, "operation", "") == "PACC_STORE_BF16"
        ]
        self.assertEqual(len(loads), 3)
        self.assertEqual(len(stores), 3)
        self.assertEqual([event.kb for event in loads], [0, 1, 2])
        self.assertEqual([event.kb for event in stores], [0, 1, 2])

    def test_pseudo_assembly_maps_one_to_one_to_dynamic_trace(self) -> None:
        problem = GemvProblem(37, 65)
        hw = HardwareContext(pacc_registers=2)
        plan = compile_plan(problem, hw)
        buffers = allocate_runtime_buffers(problem, hw, trace_only=True)
        runtime = PIMRuntime(plan, buffers)
        text = assembly_text(runtime)
        dynamic = [line for line in text.splitlines() if line.startswith("[E")]
        self.assertEqual(len(dynamic), plan.architectural_instruction_count)
        pim_dynamic = [line for line in dynamic if "/P" in line]
        for operation, line in zip((i for i in instruction_records(runtime) if i["event"] == "PIM_OP"), pim_dynamic):
            self.assertIn(f"P{operation['seq']:06d}", line)
            self.assertIn(operation["asm"], line)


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
            bundle = generate_trace_bundle(
                m=37, k=65, output=trace_path, check=True, pacc_registers=2
            )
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
            self.assertEqual(trace.header["schema"], "pim-vmm-trace-v8")
            self.assertEqual(trace.plan["schema"], "PIMPlan-v8")
            self.assertEqual(len(trace.operations), 6)
            self.assertEqual(len(trace.arch_operations), 12)
            self.assertEqual(len(trace.events), 18)
            self.assertEqual(
                [op["destination_registers"] for op in trace.operations],
                [["zmm0", "zmm1"], ["zmm2", "zmm3"], ["zmm0", "zmm1"], ["zmm2", "zmm3"], ["zmm0", "zmm1"], ["zmm0", "zmm1"]],
            )
            self.assertNotIn("result_va", trace.operations[0])
            self.assertIn("pages", trace.operations[0]["footprints"][0])
            with bundle.pc_map_csv.open(encoding="utf-8") as handle:
                pc_rows = list(csv.DictReader(handle))
            self.assertEqual(len(pc_rows), 18)
            pim_rows = [row for row in pc_rows if row["event"] == "PIM_OP"]
            self.assertEqual({row["pc"] for row in pim_rows}, {"0x401000", "0x401008"})
            self.assertEqual(pim_rows[0]["active_matrix_values"], "A[0:32,0:32]")
            self.assertEqual(pim_rows[0]["vector_32bf16_block"], "x_pad[0:32]")
            self.assertEqual([d["predecessor_event_seq"] for d in json.loads(pim_rows[0]["raw_predecessors"])], [0, 1])
            self.assertEqual([d["predecessor_event_seq"] for d in json.loads(pim_rows[2]["raw_predecessors"])], [4, 4])
            self.assertEqual(pim_rows[-1]["active_matrix_values"], "A[32:37,64:65]")
            self.assertEqual(
                pim_rows[-1]["nominal_matrix_tile"], "A_tile[32:64,64:96]"
            )
            self.assertTrue(all(not row["result_va"] for row in pim_rows))
            explanation = json.loads(bundle.explanation.read_text(encoding="utf-8"))
            self.assertEqual(explanation["lowering"]["pim_instructions"], 6)
            self.assertTrue(
                explanation["lowering"]["pc_model"]["pc_identifies_unrolled_slot"]
            )
            self.assertEqual(len(explanation["register_dependency_edges"]), 21)
            self.assertTrue(
                all(
                    edge["kind"] == "true-RAW"
                    for edge in explanation["register_dependency_edges"]
                )
            )

    def test_suite_generates_shapes_pages_and_register_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mmu = root / "mmu.json"
            mmu.write_text(
                json.dumps({"schema": "test-mmu", "levels": 4}), encoding="utf-8"
            )
            config = root / "suite.json"
            config.write_text(
                json.dumps(
                    {
                        "output_dir": str(root / "out"),
                        "address_mode": "replay",
                        "pacc_registers": 2,
                        "mmu_profile": str(mmu),
                        "page_policies": ["4k", "2m"],
                        "workloads": [
                            {"name": "square", "m": 64, "k": 64},
                            {"name": "tail", "m": 35, "k": 47},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            result = generate_trace_suite(config)
            self.assertEqual(len(result["bundles"]), 4)
            self.assertEqual(
                {item["matrix_layout"] for item in result["bundles"]},
                {"column-major"},
            )
            self.assertEqual(result["pacc_registers"], 2)
            self.assertTrue(Path(result["manifest"]).exists())

    def test_translation_replay_accepts_column_major_trace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            bundle = generate_trace_bundle(
                m=37,
                k=65,
                output=Path(directory) / "column_major.jsonl",
                pacc_registers=2,
            )
            trace = read_trace(bundle.trace)
            simulator = TranslationSimulator(trace)
            demand = simulator.run(DemandOnlyPrefetcher())
            window = simulator.run(PIMWindowPrefetcher(distance=1))
            self.assertEqual(demand.operations, 6)
            self.assertEqual(window.operations, 6)
            self.assertGreater(demand.demand_requests, 0)


if __name__ == "__main__":
    unittest.main()
