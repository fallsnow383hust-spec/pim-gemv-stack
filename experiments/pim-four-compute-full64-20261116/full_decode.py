"""Prepare a full-capture contract and normalize a completed full decode stream."""
import argparse
import bisect
from contextlib import ExitStack, contextmanager
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "experiments/qwen32b-capture"),
               str(ROOT / "experiments/stage541-layer-sampling")]
from policy import build_plan
from stream_native import Normalizer, identity, make_header
from timing_input import HEAD, SHAPES, check_cpu_row, check_pim_row
from timing_input import check_stream_identity, check_workload, require
from timing_profile import SERVICE_STREAM_RUN, STACK, capture_plan

POLICY = "full64-four-compute-v1"


def metadata(markers, inventory, workload, contract, *, require_full, routing=None):
    check_stream_identity(markers)
    check_workload(workload, routing if routing is not None else {
        "schema": "stage513-capture-routing", "coverage_source": "Pin native-boundary observer",
        "application_route_counters": False, "greedy_scan_in_roi": False,
    }, contract, traced=True)
    plan = build_plan(markers, 64, contract["model"])
    calls = [row for row in markers if row["event"] == "PIM_GEMV_BEGIN"]
    ends = {row["invocation_id"]: row["seq"] for row in markers if row["event"] == "PIM_GEMV_END"}
    shapes = list(SHAPES) * 64 + [HEAD]
    require(len(calls) == len(ends) == 898, "expected 449 GEMVs per full token")
    require(len({call["invocation_id"] for call in calls}) == len(calls), "duplicate GEMV invocation")
    for call, shape in zip(calls, shapes * 2):
        require((call["m"], call["k"]) == shape, "unexpected full-model GEMV shape")
        require(call["ldm_elements"] == call["m"] and call["accumulator_pairs"] == 4
                and call["result_dtype"] == "fp32" and call["beta"] == 0, "PIM ABI mismatch")
        require(call["seq"] < ends[call["invocation_id"]], "missing GEMV end")
    require(markers[-1]["pim_instructions"] == 62469120
            and plan["full"]["expected_pim"] == 31234560, "full token tile count mismatch")
    require(inventory["cpu_instructions"] + inventory["pim_instructions"] == plan["source_total"],
            "inventory/source count mismatch")
    if require_full:
        require(inventory["sample_layers"] == 0
                and inventory["kept_records"] == plan["source_total"]
                and inventory["lookahead_records"] == 0,
                "full64 requires an unfiltered contiguous capture; selected windows cannot fill gaps")
    return plan, calls, ends


def jobs(plan):
    entry = plan["units"][0]
    starts = {"layer1": entry["warmup_begins"]["1"],
              "layer4": entry["warmup_begins"]["4"], "token1": 0}
    return [{"name": "full64-warm-" + label, "unit": "full", "case": "baseline",
             "warmup": label, "warmup_begin": start, "begin": plan["full"]["begin"],
             "end": plan["full"]["end"], "expected_pim": plan["full"]["expected_pim"],
             "measurement_layers": 64, "measurement_includes_entry_and_head": True}
            for label, start in starts.items()]


def full_capture_plan(plan):
    capture = capture_plan(SERVICE_STREAM_RUN)
    old_dest = str(STACK / SERVICE_STREAM_RUN / "qwen32b-first-v1")
    new_dest = str(STACK / "qwen32b-full64-20261116-v1" / "full64")
    argv = [value.replace(old_dest, new_dest) for value in capture["capture_argv"]]
    argv[argv.index("-sample_layers") + 1] = "0"
    capture.update(profile=POLICY, run_name="qwen32b-full64-20261116-v1",
                   selected_only=False, capture_argv=argv,
                   expected_pim_instructions=62469120,
                   observed_previous_source_instructions=plan["source_total"])
    return capture


def vm_inventory(inventory, calls):
    ranges = []
    for key in ("cpu_page_ranges", "code_page_ranges", "matrix_page_ranges", "vector_page_ranges"):
        ranges.extend(inventory[key])
    ranges.extend([call["result_va"] // 4096,
                   (call["result_va"] + call["k"] * 4 - 1) // 4096 + 1] for call in calls)
    merged = []
    for begin, end in sorted(ranges):
        if merged and begin <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([begin, end])
    return {"event": "VM_PAGES", "asid": 1,
            "segments": [{"va_base": begin * 4096, "length": (end - begin) * 4096,
                          "page_size": 4096} for begin, end in merged]}


def trace_header(plan, inventory, vm, job, paths):
    remap = {str(reg): i + 1 for i, reg in enumerate(sorted(inventory["registers"]))}
    pages = [[1, page * 4096] for begin, end in inventory["code_page_ranges"]
             for page in range(begin, end)]
    require(pages and len({base for _, base in pages}) == len(pages), "invalid instruction page inventory")
    settings = {"plan": plan, "remap": remap, "source": str(paths[0]),
                "vm_sha256": hashlib.sha256(json.dumps(vm, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}
    header = make_header(settings, job)
    header.update(policy_id=POLICY, source_parts=[str(p) for p in paths], instruction_pages=pages)
    return header


@contextmanager
def raw_input(paths):
    if len(paths) == 1 and paths[0].suffix == ".zst":
        with subprocess.Popen(["zstd", "-q", "-dc", "--long=25", "--", str(paths[0])],
                              stdout=subprocess.PIPE, bufsize=1 << 20) as process:
            try:
                yield process.stdout
                require(process.wait() == 0, "zstd integrity check failed")
            finally:
                process.stdout.close()
                if process.poll() is None:
                    process.terminate()
    elif len(paths) == 1 and paths[0].suffix not in (".gz", ".gzpart"):
        with paths[0].open("rb") as source:
            yield source
    else:
        from receive_stream import ChunkReader
        with io.BufferedReader(ChunkReader(paths)) as chunks, gzip.GzipFile(fileobj=chunks) as source:
            yield source


def normalize_rows(stream, emit, normalizer, job, plan, calls, ends, vm, *, code_pages=None, progress=None):
    by_id = {call["invocation_id"]: call for call in calls}
    tile_counts = {key: 0 for key in by_id}
    counts = {"warm_cpu": 0, "warm_pim": 0, "measured_cpu": 0, "measured_pim": 0}
    source_count = 0
    page_starts = [segment["va_base"] for segment in vm["segments"]]
    previous_cpu = None
    previous_event = None
    for raw in stream:
        require(len(raw) <= 1 << 20, "oversized instruction record")
        row = json.loads(raw)
        if row["event"] == "SAMPLE_SEGMENT":
            require(row["keep"] is True and row["seq"] == source_count, "filtered/misordered control frame")
            continue
        require(row["seq"] == source_count, "missing or reordered source instruction")
        event = row["event"]
        require(event in ("CPU_INSTR", "PIM_OP"), "unexpected instruction kind")
        if code_pages is not None:
            require(row["pc"] // 4096 in code_pages, "instruction PC outside new capture inventory")
        if previous_cpu is not None:
            require(row["cpu_instruction_index"] == previous_cpu + int(previous_event == "CPU_INSTR"),
                    "CPU instruction index discontinuity")
        previous_cpu, previous_event = row["cpu_instruction_index"], event
        if event == "CPU_INSTR":
            check_cpu_row(row)
            for access in row["memory_accesses"]:
                index = bisect.bisect_right(page_starts, access["va"]) - 1
                require(index >= 0, "CPU access missing from page inventory")
                segment = vm["segments"][index]
                require(access["va"] + access["bytes"] <= segment["va_base"] + segment["length"],
                        "CPU access crosses an unlisted page")
        else:
            call_id = row["invocation_id"]
            require(call_id in by_id, "unknown PIM invocation")
            call = by_id[call_id]
            require(call["seq"] <= source_count < ends[call_id], "PIM outside GEMV boundary")
            check_pim_row(row, call, tile_counts[call_id], plan["register_names"])
            tile_counts[call_id] += 1
        if source_count >= job["warmup_begin"]:
            kind = "cpu" if event == "CPU_INSTR" else "pim"
            prefix = "warm_" if source_count < job["begin"] else "measured_"
            counts[prefix + kind] += 1
            emit(normalizer.line(raw, source_count, job["warmup_begin"]))
        source_count += 1
        if progress is not None and source_count % 10000000 == 0:
            progress(source_count, counts)
    require(source_count == plan["source_total"] == job["end"], "incomplete full-model stream")
    for call_id, count in tile_counts.items():
        call = by_id[call_id]
        require(count == (call["m"] // 32) * (call["k"] // 32), "missing/duplicate PIM tiles")
    require(counts["measured_pim"] == job["expected_pim"], "measured full-token PIM mismatch")
    require(counts["measured_cpu"] + counts["measured_pim"] == job["end"] - job["begin"],
            "measured instruction count mismatch")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "normalize"))
    parser.add_argument("--markers", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--workload", type=Path, required=True)
    parser.add_argument("--routing", type=Path)
    parser.add_argument("--contract", type=Path, default=ROOT / "reports/qwen32b-capture-20261102/input-contract.json")
    parser.add_argument("--trace", type=Path, nargs="+")
    parser.add_argument("--warmup", choices=("layer1", "layer4", "token1"), default="token1")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    markers = [json.loads(line) for line in args.markers.read_bytes().splitlines()]
    inventory = json.loads(args.inventory.read_bytes())
    workload = json.loads(args.workload.read_bytes())
    contract = json.loads(args.contract.read_bytes())
    routing = json.loads((args.routing or args.workload.with_name("routing.json")).read_bytes())
    plan, calls, ends = metadata(markers, inventory, workload, contract,
                                 require_full=args.mode == "normalize", routing=routing)
    require(not args.output.exists(), "output already exists")
    if args.mode == "plan":
        spec = {"schema": POLICY, "capture": full_capture_plan(plan), "jobs": jobs(plan),
                "existing_input_is_full": inventory["sample_layers"] == 0
                    and inventory["kept_records"] == plan["source_total"],
                "default_warmup": "token1", "formal_results": 0}
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(spec, out, indent=2)
            out.write("\n")
        print(json.dumps({"status": "prepared", "full_input_available": spec["existing_input_is_full"]}))
        return
    require(args.trace and args.receipt, "normalize requires --trace and --receipt")
    require(not args.receipt.exists(), "receipt already exists")
    job = next(job for job in jobs(plan) if job["warmup"] == args.warmup)
    vm = vm_inventory(inventory, calls)
    header = trace_header(plan, inventory, vm, job, args.trace)
    sources = {str(path): identity(path) for path in args.trace}
    digest = hashlib.sha256()
    partial = args.output.with_name(args.output.name + ".partial")
    with ExitStack() as stack:
        stream = stack.enter_context(raw_input(args.trace))
        raw_output = stack.enter_context(partial.open("xb"))
        output = stack.enter_context(gzip.GzipFile(fileobj=raw_output, mode="wb", mtime=0, filename="")) \
            if args.output.suffix == ".gz" else raw_output
        def emit(row):
            digest.update(row)
            output.write(row)
        for record in (header, vm):
            emit(json.dumps(record, separators=(",", ":")).encode() + b"\n")
        counts = normalize_rows(stream, emit, Normalizer(header["register_full_to_dense"]), job,
                                plan, calls, ends, vm, code_pages={va // 4096 for _, va in header["instruction_pages"]})
        require(all(identity(path) == sources[str(path)] for path in args.trace), "source changed during normalization")
    os.link(partial, args.output)
    partial.unlink()
    result = {"status": "passed_full64_input", "job": job, "counts": counts,
              "normalized_plain_sha256": digest.hexdigest(), "source_identity": sources,
              "scope": "full contiguous input integrity; performance and numeric accuracy not measured"}
    with args.receipt.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
    print(json.dumps({"status": result["status"], "counts": counts}))


if __name__ == "__main__":
    main()
