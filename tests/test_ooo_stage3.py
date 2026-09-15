from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from pimstack.isa import expand_pim_addresses, hardware_view
from pimstack.model import GemvProblem, HardwareContext
from pimstack.ooo_stage3 import validate_audit, variants
from pimstack.plan import compile_plan
from pimstack.runtime import PIMRuntime, allocate_runtime_buffers
from pimstack.trace import read_trace, write_trace


class Stage3AuditTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads((Path(__file__).resolve().parents[1] / "configs/stage3_translation_isolation.json").read_text())

    def test_ablations_change_exactly_one_parameter(self):
        for mode, cfg in variants(self.profile).items():
            self.assertEqual(cfg["core"], self.profile["core"])
            changed = [key for key in cfg["pim"] if cfg["pim"][key] != self.profile["pim"][key]]
            self.assertEqual(changed, {"baseline": [], "late_address": ["early_translation"],
                                      "serial_engine": ["inflight"], "ideal_translation": ["ideal_translation"]}[mode])

    def test_independent_auditor_rejects_corrupt_raw_pa_order_and_counts(self):
        problem, hw = GemvProblem(1, 1), HardwareContext(pacc_registers=1)
        runtime = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True))
        with tempfile.TemporaryDirectory() as folder:
            trace_path = write_trace(runtime, Path(folder) / "trace.jsonl")
            trace = read_trace(trace_path)
            rows, writer = [], {}
            naddresses = 0
            submission_order = 0
            for ins in trace.events:
                seq = ins["event_seq"] + 1
                start = seq * 100
                if ins["event"] == "PIM_OP":
                    kind, naddr, accesses = 3, 3, expand_pim_addresses(hardware_view(ins))
                elif ins["operation"] == "VMOVDQU16":
                    kind, naddr = 2, 1
                    accesses = [{"va": ins["result_va"], "length": 2, "access": "W"}]
                else:
                    kind, naddr, accesses = 0, 0, []
                addresses = []
                for address_index, a in enumerate(accesses):
                    pte = trace.page_table.translate(a["va"])
                    addresses.append({"va": a["va"], "bytes": a["length"], "write": a["access"] == "W",
                        "pa": pte.pa_base + a["va"] - pte.va_base, "page_shift": pte.page_size.bit_length() - 1,
                        "submitted": start + 2 + address_index // 4, "submission_order": submission_order,
                        "completed": start + 3 + address_index // 4, "path": "walk", "returned": True, "fault": False})
                    submission_order += 1
                naddresses += len(addresses)
                rows.append({"id": seq, "pc": ins["pc"], "kind": kind, "fault": False,
                    "dispatched": start, "renamed": start + 1, "address_ready": start + 1, "data_ready": start + 1,
                    "translation_issue_start": start + 2 if addresses else None,
                    "translation_issue_done": max(a["submitted"] for a in addresses) if addresses else None,
                    "translation_issue_span_cycles": max(a["submitted"] for a in addresses) - start - 1 if addresses else None,
                    "translations_done": max(a["completed"] for a in addresses) if addresses else None, "issued": start + 20,
                    "completed": start + 60, "retired": start + 61, "physical_sources": list(range(naddr + len(ins["source_registers"]))),
                    "physical_destinations": list(range(100, 100 + len(ins["destination_registers"]))),
                    "source_producers": [0] * naddr + [writer[reg] for reg in ins["source_registers"]], "engine": 0, "addresses": addresses})
                for reg in ins["destination_registers"]:
                    writer[reg] = seq
            count = len(rows)
            summary = {"status": "passed", "retired": count, "cycles": count * 100 + 61,
                "cycle_partition": {"test": count * 100 + 61}, "peak_rob": 1, "peak_translation_queue": 1,
                "peak_ready_queue": 1, "peak_pim_inflight": 1, "peak_stock_lq": 0,
                "shared_dtlb_request_width": 4, "dtlb_request_slots": naddresses,
                "translation_groups_started": sum(bool(row["addresses"]) for row in rows),
                "mmu_config": {"l1_ports": 4},
                "translation_requests": naddresses, "translation_responses": naddresses, "pim_issued": 1}
            audit = {"instructions": rows, "summary": summary}
            self.assertEqual(validate_audit(trace_path, audit, self.profile)["status"], "passed")
            hierarchy_profile = deepcopy(self.profile)
            hierarchy_profile["memory_hierarchy"] = {"enabled": True}
            hierarchy_audit = deepcopy(audit)
            data_count = 0
            for row in hierarchy_audit["instructions"]:
                row["data_accesses"] = []
                if row["kind"] not in (1, 2):
                    continue
                for translated in row["addresses"]:
                    cursor, end = translated["pa"], translated["pa"] + translated["bytes"]
                    while cursor < end:
                        length = min(end - cursor, 64 - cursor % 64)
                        row["data_accesses"].append({"token": data_count + 1, "pa": cursor, "bytes": length,
                            "write": row["kind"] == 2, "submitted": row["translations_done"],
                            "completed": row["translations_done"]})
                        cursor += length
                        data_count += 1
            hierarchy_audit["summary"]["data_requests"] = data_count
            hierarchy_audit["summary"]["data_responses"] = data_count
            self.assertEqual(validate_audit(trace_path, hierarchy_audit, hierarchy_profile)["data_accesses"], data_count)
            corrupt_data = deepcopy(hierarchy_audit)
            target = next(row for row in corrupt_data["instructions"] if row["data_accesses"])
            target["data_accesses"][0]["pa"] += 64
            with self.assertRaises(ValueError):
                validate_audit(trace_path, corrupt_data, hierarchy_profile)
            pim_index = next(i for i, row in enumerate(rows) if row["kind"] == 3)
            for corruption in ("producer", "pa", "issue", "retirement", "count", "cycle_partition", "oracle"):
                bad = deepcopy(audit)
                row = bad["instructions"][pim_index]
                if corruption == "producer": row["source_producers"][-1] = 999
                elif corruption == "pa": row["addresses"][0]["pa"] += 4096
                elif corruption == "issue": row["issued"] = row["addresses"][0]["completed"]
                elif corruption == "retirement": row["retired"] = 1
                elif corruption == "count": bad["summary"]["retired"] -= 1
                elif corruption == "cycle_partition": bad["summary"]["cycle_partition"]["test"] += 1
                elif corruption == "oracle": row["addresses"][0]["path"] = "ideal-translation-oracle"
                with self.subTest(corruption=corruption), self.assertRaises(ValueError):
                    validate_audit(trace_path, bad, self.profile)


if __name__ == "__main__":
    unittest.main()
