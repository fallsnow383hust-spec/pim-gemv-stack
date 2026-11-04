"""32B abstract PIM input: structural workload checks and the x86 tile schedule.

Running this file reads only small metadata receipts. No model, tensor values,
logits, old trace payload, simulator, or server connection is needed.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[2]
FIRST = ROOT / "reports/qwen32b-capture-20261102"
ROUND2 = ROOT / "reports/qwen32b-rss-20261103"
CONTRACT_SHA = "973b3d28c22c5c41d052e876410e0b559cfd8f35b67002d00168a4878e4348c9"
SHAPES = ((5120, 5120), (5120, 1024), (5120, 1024), (5120, 5120),
          (5120, 27648), (5120, 27648), (27648, 5120))
HEAD = (5120, 152064)
SELECTED = (1, 11, 32, 53, 64)
PHASES = ("warmup_decode", "measured_decode")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_verified(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, f"modified metadata: {path.name}")
    return json.loads(data)


def check_workload(workload, routing, contract, *, traced):
    expected = dict(schema="stage510-decode-v1", passed=True, traced=traced,
                    mode="explicit_teacher_forcing", reference_gemm=False, eos_early=False,
                    prompt_tokens=55, warmup_decode_tokens=1, measured_decode_tokens=1,
                    completed_decode_tokens=2, context_capacity=256, threads=1, gpu_layers=0,
                    kv_cache_type="f32", prefill_in_trace=False, warmup_in_trace=True,
                    pim_matrix_layout="column-major", pim_accumulator_pairs=4, vocab_size=152064,
                    prompt_token_ids=contract["prompt_token_ids"],
                    decode_input_token_ids=contract["teacher_token_ids"])
    for key, value in expected.items():
        require(workload.get(key) == value, "workload: " + key)
    if traced:
        # The frozen Stage513 build deliberately omits application counters.
        # The audit must check the actual 898 Pin boundaries and tile stream.
        require(routing == {"schema": "stage513-capture-routing", "coverage_source": "Pin native-boundary observer",
                            "application_route_counters": False, "greedy_scan_in_roi": False}, "capture routing note")
        return
    require(routing["schema"] == "stage510-routing-v1" and routing["overflow"] == 0
            and routing["single_application_thread"], "routing metadata")
    records = routing["records"]
    require(not any(r["weight_type"] == "bf16" and r["route"] == "cpu_fallback" for r in records),
            "unexpected BF16 fallback")
    expected_calls = Counter(SHAPES * 64 + (HEAD,))
    for phase in PHASES:
        counts = Counter()
        for r in records:
            if r["phase"] == phase and r["route"] == "pim_bf16_gemv":
                require((r["tokens"], r["batches"], r["status"], r["weight_type"]) == (1, 1, 0, "bf16")
                        and r["calls"] > 0, "unexpected GEMV route")
                counts[r["reduction"], r["outputs"]] += r["calls"]
        require(counts == expected_calls, f"wrong call shapes or counts: {phase}")


def tile_at(m, k, ordinal):
    """gemv.S: group of four column tiles, then reduction stripe, then slot."""
    require(m > 0 and k > 0 and not (m % 32 or k % 32), "expected full 32x32 tiles")
    rows, cols = m // 32, k // 32
    require(0 <= ordinal < rows * cols, "tile outside call")
    group, within = divmod(ordinal, rows * 4)
    active = min(4, cols - 4 * group)
    stripe, slot = divmod(within, active)
    column = group * 4 + slot
    return slot, column * 32 * (2 * m) + 64 * stripe, 64 * stripe


def check_pim_row(row, call, ordinal, register_map):
    slot, dm, dx = tile_at(call["m"], call["k"], ordinal)
    require(row["operation"] == "PIM_VMM_ACC" and row["matrix_layout"] == "column-major"
            and row["pim_capture"] == "native-instruction", "unexpected PIM operation")
    require((row["slot"], row["matrix_va"] - call["matrix_va"], row["vector_va"] - call["vector_va"])
            == (slot, dm, dx), "PIM slot, address or tile issue order")
    require(row["address_inputs"] == dict(r8=row["matrix_va"], r9=row["vector_va"], r10=2*call["m"], rax=32, rcx=32),
            "PIM register operands")
    pair = [register_map[f"zmm{2*slot}"], register_map[f"zmm{2*slot+1}"]]
    require(row["source_registers"] == row["destination_registers"] == pair, "PIM accumulator dependency")
    require(row["address_source_registers"] == [register_map[n] for n in ("r8", "r9", "r10", "rax", "rcx")],
            "PIM address dependency")


def check_cpu_row(row):
    require(bool(row["cpu_opcode"]) and type(row["is_branch"]) is bool and type(row["branch_taken"]) is bool
            and (not row["branch_taken"] or row["is_branch"]), "invalid CPU instruction or branch")
    reads, writes = [], []
    for access in row["memory_accesses"]:
        require(type(access["write"]) is bool and access["va"] >= 0 and access["bytes"] > 0, "CPU access")
        (writes if access["write"] else reads).append(access["va"])
    require(reads == row["source_memory"] and writes == row["destination_memory"], "CPU read/write addresses")


def check_stream_identity(markers):
    """native-pim-jsonl-v1 stores the strict owner in the marker sidecar."""
    meta, summary = markers[0], markers[-1]
    require(meta["event"] == "TRACE_META" and summary["event"] == "TRACE_SUMMARY"
            and meta["schema"] == "pim-marker-sidecar-v3"
            and meta["cpu_trace_format"] == "native-pim-jsonl-v1"
            and meta["collector_version"] == "pim_mix_tracer_v12"
            and meta["strict_single_thread"] is True and meta["cores"] == meta["threads"] == 1,
            "unsupported stream identity metadata")
    require(all(r["core_id"] == 2 and r["thread_id"] == 0 for r in markers),
            "marker core or thread")
    require(summary["single_thread_violations"] == summary["core_migrations"] == 0
            and summary["collector_failed"] is False and summary["application_exit_code"] == 0
            and summary["roi_instructions_by_thread"] == {"0": summary["total_instructions"]},
            "stream owner violation or incomplete owner accounting")
    return 2, 0


def check_stream_header(row, expected_control, identity):
    """Native rows inherit checked sidecar identity; reject any conflicting fields."""
    if "core_id" in row or "thread_id" in row:
        require((row.get("core_id"), row.get("thread_id")) == identity, "row core or thread")
    if row["event"] == "SAMPLE_SEGMENT":
        require(expected_control is not None, "extra control frame")
        require({key: row[key] for key in expected_control} == expected_control,
                "control frame order or fields")
        return True
    return False


def check_transport(t, label):
    require(t["status"] == "complete", "no complete trace: " + t["status"])
    selected, footer = t["streams"]["selected"], t["footer"]
    require(t["label"] == label and t["handshake"]["streams"] == ["selected"]
            and footer["status"] == "complete" and not footer["errors"] and selected["frames"] > 0
            and selected["frames"] == footer["streams"]["selected"]["frames"]
            and selected["bytes"] == footer["streams"]["selected"]["gzip_bytes"]
            and selected["sha256"] == footer["streams"]["selected"]["gzip_sha256"]
            and selected["parts"], "incomplete selected transport")
    for i, part in enumerate(selected["parts"]):
        require(part["file"] == f"selected-{i:04d}.gzpart" and 0 < part["bytes"] <= 128 << 20, "invalid selected chunk")
    require(sum(p["bytes"] for p in selected["parts"]) == selected["bytes"] < 8 << 30, "invalid trace bytes")


def expected_schedule():
    # Layer sets are one-based. A window's prior four layers are contiguous;
    # the measured entry also includes the previous decode's tail and head.
    warm_layers = set(range(61, 65))
    measured_layers = warm_layers.union(*(range(max(1, layer - 4), layer + 1) for layer in SELECTED))
    per_layer = sum(m // 32 * (k // 32) for m, k in SHAPES)
    head = HEAD[0] // 32 * (HEAD[1] // 32)
    counts = {phase: dict(total_gemv=449, full_tiles=64 * per_layer + head,
                          union_layers=sorted(layers), head_included=True,
                          union_tiles=len(layers) * per_layer + head)
              for phase, layers in zip(PHASES, (warm_layers, measured_layers))}
    require(sum(p["union_tiles"] for p in counts.values()) == 13424640, "frozen union size")
    return counts


def exercise_kernel(m, k):
    """One shape, no matrix allocation and no multiply-add. Stream a compact digest."""
    # This loop follows .Lgroup/.Lrow/PIM_SLOT. tile_at independently decodes
    # the issue ordinal used by the mixed-trace checker.
    n = (m // 32) * (k // 32)
    seen = bytearray((n + 7) // 8)
    digest = sha256()
    event = struct.Struct("<BQQ")
    issued = 0
    for group_column in range(0, k, 128):
        for row in range(0, m, 32):
            for slot, col in enumerate(range(group_column, min(group_column + 128, k), 32)):
                dm, dx = 2 * (col * m + row), 2 * row
                require(tile_at(m, k, issued) == (slot, dm, dx), "tile issue order mismatch")
                byte, bit = divmod(col // 32 * (m // 32) + row // 32, 8)
                require(not seen[byte] & (1 << bit), "duplicate tile")
                seen[byte] |= 1 << bit
                digest.update(event.pack(slot, dm, dx))
                issued += 1
    require(issued == n, "incomplete kernel coverage")
    return dict(m=m, k=k, unique_tiles=issued, slot_and_offsets_sha256=digest.hexdigest())


def preflight():
    contract = read_verified(FIRST / "input-contract.json", CONTRACT_SHA)
    digests = {"workload.json": "f0f46b40297f0b208d3beaa0f93f7947e04307cbf75c3fa23cc9891fd567f6d2",
               "routing.json": "e8ce74ef7faaa09bb0cac1d4cb0ed9cd7efaeb88cfed0a26c1c213156a820c60"}
    workload, routing = (read_verified(ROUND2 / "qwen32b-reference" / n, h) for n, h in digests.items())
    check_workload(workload, routing, contract, traced=False)
    schedule = expected_schedule()
    return dict(schema="qwen32b-pim-structure-v1", status="passed_schedule_preflight",
                evidence="counts from saved routing; tile order derived from x86 gemv.S",
                input_sha256=CONTRACT_SHA, routing_and_workload_sha256=digests,
                schedule=schedule, full_gemv=898, full_pim=sum(x["full_tiles"] for x in schedule.values()),
                selected_pim=sum(x["union_tiles"] for x in schedule.values()), expected_control_frames=132,
                numeric_check="not_required", actual_trace_verified=False, cycles_measured=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--tile", type=int, nargs=3, metavar=("M", "K", "ORDINAL"),
                        help="show zero-based slot and offsets in bytes from this call's base addresses")
    group.add_argument("--exercise", action="store_true", help="exercise one GEMV of each 32B shape without values")
    args = parser.parse_args()
    if args.tile:
        slot, matrix, vector = tile_at(*args.tile)
        print(json.dumps(dict(slot=slot, matrix_offset=matrix, vector_offset=vector,
                              accumulator_registers=[f"zmm{2*slot}", f"zmm{2*slot+1}"])))
    else:
        receipt = preflight()
        if args.exercise:
            receipt["shape_exercises"] = [exercise_kernel(m, k) for m, k in sorted(set(SHAPES + (HEAD,)))]
            receipt["digest_encoding"] = "per issue: little-endian u8 slot, u64 matrix byte offset, u64 vector byte offset"
        print(json.dumps(receipt, indent=2))
