"""Run paired shared-PTW measurements over existing 32B capture data."""

import fcntl
import hashlib
import inspect
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time
import traceback

from ram_workspace import GIB, HostMemoryReserveReached, available_memory, enter, monitored, read, save, timestamp

ROOT = Path(__file__).resolve().parent
SERVER_ROOT = Path("/tmp/pim-shared-ptw-32b-20261124")
FROZEN = Path("/dev/shm/pim-four-compute-full64-20261116-side-01a1e3e8")
STRATA = Path("/tmp/pim-four-compute-strata-20261116-v1")
CAPACITY = Path("/tmp/pim-ptw-capacity-32b-20261117")
ORACLES = Path("/tmp/pim-four-oracle-shared-20261117")
FULL = Path("/tmp/pim-qwen32b-full64-20261117")
FULL_TOOLS = FULL / "package/experiments/pim-four-compute-full64-20261116"
QUALIFIED = Path("/tmp/pim-shared-ptw-20261123.FuK3Mzfk/compat/qualification/build-itlb/pim_ooo")
PIPE = FROZEN / "configs/champsim_pipeline_4level_itlb_4compute.json"
BINARY = ROOT / "pim_ooo"
PROFILE = ROOT / "shared.cfg"
LANES = {"a": 16, "b": 20}
ADMISSION = 33 * GIB
RESERVE = 16 * GIB
MEMORY_MAX = 20 * GIB
WEIGHTS = {"layer-001": 1, "layer-011": 20, "layer-032": 21, "layer-053": 21,
           "layer-064": 1, "head_tail": 1, "entry": 1}
MODES = {
    "baseline": {},
    "compression": {"l1_stride_compression": 1},
    "leaf-release": {"pwc_leaf_wait_release": 1},
    "combined": {"l1_stride_compression": 1, "pwc_leaf_wait_release": 1},
}
FULL_WINDOWS = {"full-token1": ("baseline", "combined", "compression", "leaf-release"),
                "full-layer1": ("baseline", "combined"), "full-layer4": ("baseline", "combined")}
RESOURCES = dict(l1_mshrs=8, stlb_mshrs=16, pending_queue=4, walkers=1, page_table_levels=4,
                 ptw_concurrent_walks=4, ptw_mshr_size=4)
PINNED = {
    "binary": "b2d8c34f8401c2d648779bbce7c8eb0860591d28a2b1fb03209a7805ee843f23",
    "pipeline": "a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3",
    "config": "93599f3de0055eac87f8297b061eb331aafd13a39782ee0145c9a7efcc93ebf9",
    "sampled_feeder": "f9519cbc0d60e9206adb1511ed9bcdb8e212a35f24fb616d103c0d09b045891b",
    "sampled_jobs": "4a34e40da8179fb366f749a65791e4199b5875160c2f9c36e7b222f1c420d0d5",
    "full_feeder": "d5acf0777a52de4ba388c4e74633d752f548819e9fb9581f7860b41d7723af59",
    "envelope": "5dae80b9e627984740cce46871ae8059af569b1d4d6f5ea0787af89424fe38ad",
}
ENV = dict(LD_PRELOAD="/usr/lib/x86_64-linux-gnu/libjemalloc.so.2",
           MALLOC_CONF="narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0",
           PIM_HOST_ASYNC_TRACE="0", PIM_HOST_TYPED_TRACE="0")


def check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def key(window, mode):
    return f"{window}--{mode}"


def unit(lane):
    return f"pim-sharedptw-32b-{lane}-20261124"


def sampled_tools():
    sys.path.extend(map(str, (CAPACITY, ORACLES, STRATA)))
    from strata_campaign import inspect_case, reference_jobs
    from strata_feed import feed
    check(sha(Path(inspect.getfile(feed))) == PINNED["sampled_feeder"] and
          sha(Path(inspect.getfile(inspect_case))) == PINNED["sampled_jobs"], "sampled feeder version")
    return reference_jobs(), feed


def full_tools():
    sys.path.insert(0, str(FULL_TOOLS))
    import full64_replay
    check(sha(Path(full64_replay.__file__)) == PINNED["full_feeder"], "continuous feeder version")
    return full64_replay


def frozen_reference(window, jobs):
    if window in WEIGHTS:
        name = window + "-warm1"
        path = STRATA / name
        return jobs[name], read(path / "input.json"), path / "output.json"
    warm = window.removeprefix("full-")
    accepted = read(FULL / "baseline" / warm / "accepted.json")
    path = FULL / accepted["attempt"] / "output.json"
    check(sha(path) == accepted["metrics"]["output_sha256"], "historical full-window output changed")
    return accepted["input"]["job"], accepted["input"], path


def preflight():
    check(ROOT == SERVER_ROOT and not (ROOT / "plan.json").exists(), "new campaign workspace required")
    for path, label in ((QUALIFIED, "binary"), (PIPE, "pipeline"), (PROFILE, "config"),
                        (ROOT / "ram_workspace.py", "envelope")):
        check(sha(path) == PINNED[label], f"{label} differs from accepted source")
    check(sha(FULL_TOOLS / "full64_replay.py") == PINNED["full_feeder"], "continuous feeder source")
    trace = FULL / "capture/native.jsonl.zst"
    st = trace.stat()
    identity = dict(bytes=st.st_size, mtime_ns=st.st_mtime_ns, inode=st.st_ino, device=st.st_dev)
    capture = read(FULL / "capture/capture.json")
    check(capture["status"] == "capture_complete" and capture["compressed"]["bytes"] == st.st_size,
          "continuous capture unavailable")
    jobs, _ = sampled_tools()
    controls = read(CAPACITY / "controls32.json")
    plan = {}
    for window in (*WEIGHTS, *FULL_WINDOWS):
        job, evidence, reference_path = frozen_reference(window, jobs)
        if window in WEIGHTS:
            control = controls[window + "-warm1"]
            check(evidence["submitted_sha256"] == control["input_sha256"] and
                  WEIGHTS[window] == control["weight"], "sampled trace identity or weight")
        else:
            check(evidence["source_identity"] == identity and
                  evidence["compressed_sha256"] == capture["compressed"]["sha256"], "continuous trace identity")
        summary = read(reference_path)["summary"]
        mode_order = tuple(MODES) if window in WEIGHTS else FULL_WINDOWS[window]
        plan[window] = dict(job=job, input=evidence, layout=summary["physical_layout"],
                            backend=summary["bounded_backend"]["config"], modes=mode_order)

    for directory in ("results", "failures", "locks", "lanes", "attempts", "configs"):
        (ROOT / directory).mkdir(exist_ok=True)
    shutil.copyfile(QUALIFIED, BINARY)
    BINARY.chmod(0o500)
    check(sha(BINARY) == PINNED["binary"], "copied simulator digest")
    configs = {}
    for mode, switches in MODES.items():
        cfg = ROOT / "configs" / (mode + ".cfg")
        cfg.write_bytes(PROFILE.read_bytes() + "".join(f"{k} {v}\n" for k, v in switches.items()).encode())
        configs[mode] = sha(cfg)
    save(ROOT / "plan.json", dict(time=timestamp(), windows=plan, weights=WEIGHTS, configs=configs,
         fingerprints=PINNED, driver_sha256=sha(Path(__file__)), cores=LANES, admission=ADMISSION,
         reserve=RESERVE, memory_max=MEMORY_MAX, planned=sum(len(row["modes"]) for row in plan.values())))


def feed(window, folder):
    expected = read(ROOT / "plan.json")["windows"][window]
    check(folder.parent.parent.parent == ROOT / "attempts" and folder.parent.parent.name == window and
          folder.parent.name in expected["modes"] and folder.name.isdecimal(), "unexpected feeder destination")
    if window in WEIGHTS:
        _, replay = sampled_tools()
        replay(window + "-warm1", source_dir=STRATA, evidence_dir=folder)
        return

    r = full_tools()
    receipt, inventory, plan, calls, ends, vm = r.describe()
    job = next(item for item in r.jobs(plan) if item["warmup"] == window.removeprefix("full-"))
    check(job == expected["job"] and r.identity(r.RAW) == expected["input"]["source_identity"],
          "continuous feeder contract")
    header = r.trace_header(plan, inventory, vm, job, [r.RAW])
    code_pages = {base // 4096 for _, base in header["instruction_pages"]}
    digest = hashlib.sha256()
    out = sys.stdout.buffer

    def emit(data):
        out.write(data)
        digest.update(data)

    def progress(seq, counts):
        save(folder / "input-progress.json", dict(time=timestamp(), source_records=seq, counts=counts))

    for record in (header, vm):
        emit(json.dumps(record, separators=(",", ":")).encode() + b"\n")
    out.flush()
    normal = r.Normalizer(header["register_full_to_dense"])
    with r.raw_input([r.RAW]) as source:
        counts = r.normalize_rows(source, emit, normal, job, plan, calls, ends, vm,
                                  code_pages=code_pages, progress=progress)
    out.flush()
    evidence = dict(job=job, counts=counts, submitted_sha256=digest.hexdigest(),
                    compressed_sha256=receipt["compressed"]["sha256"], source_identity=r.identity(r.RAW),
                    inventory_counts=[sum(row["length"] // 4096 for row in vm["segments"]), len(code_pages)])
    check(evidence == expected["input"], "continuous normalized bytes changed")
    save(folder / "input.json", evidence)


def validate(summary, expected, mode):
    job = expected["job"]
    measured = summary["measurement"]
    mmu = summary["mmu"]
    check(summary["status"] == "passed" and summary["mmu_resources"] == RESOURCES, "shared PTW configuration")
    check(summary["physical_layout"] == expected["layout"] and
          summary["bounded_backend"]["config"] == expected["backend"], "layout or PIM backend changed")
    check(measured["cycles"] > 0 and measured["retired"] == job["end"] - job["begin"] and
          measured["warmup_instructions"] == job["begin"] - job["warmup_begin"] and
          measured["pim_instructions"] == job["expected_pim"], "formal ROI population")
    itlb = summary["instruction_translation"]
    memory = summary["memory_hierarchy"]
    check(itlb["itlb_mshrs"] == 4 and itlb["final_itlb_mshrs"] == 0 and
          summary["mmu_final_occupancy"] == [0] * 5 and mmu["final_ptw_mshrs"] == 0, "MMU drain")
    check(0 < mmu["peak_ptw_mshrs"] <= 4 and 0 < mmu["peak_walkers"] <= 4 and
          mmu["peak_l1_mshrs"] <= 8 and mmu["peak_stlb_mshrs"] <= 16 and mmu["peak_ptw_queue"] <= 4,
          "PTW or translation capacity")
    check(summary["mmu_config"]["pte_line_limit"] is None and
          summary["pte_path"] == "shared L1D/L2/LLC/DRAM hierarchy" and
          memory["pte_issued"] == memory["pte_completed"] > 0, "PTE timing and completion")
    check(itlb["requests"] == itlb["completed"] == itlb["hits"] + itlb["misses"] and itlb["requests"] > 0,
          "instruction translation completion")
    check(summary["translation_requests"] == summary["translation_responses"] and
          summary["data_requests"] == summary["data_responses"], "translation/data completion")
    check(not any(summary.get(flag) for flag in ("ideal_translation_oracle", "all_demand_l1_hit",
          "pim_perfect_l1_counterfactual", "perfect_l1_counterfactual")) and
          not summary["neighborhood"]["enabled"] and summary["prefetch"]["issued"] == 0, "unrequested shortcut")
    leaf = mmu["leaf_wait"]
    release = "pwc_leaf_wait_release" in MODES[mode]
    compressed = "l1_stride_compression" in MODES[mode]
    check(leaf["release_on_accept"] == release and
          leaf["release_count"] == leaf["release_completed"] and bool(leaf["release_count"]) == release,
          "leaf policy and completion")
    check(("l1_stride_compression" in mmu) == compressed, "compression policy")
    if compressed:
        group = mmu["l1_stride_compression"]
        check(group["members_admitted"] == group["members_expanded"] == group["members_completed"] > 0 and
              group["entries_allocated"] == group["entries_freed"] > 0, "compression completion")


def run_case(window, mode, folder, plan, cg):
    expected = plan["windows"][window]
    cfg = ROOT / "configs" / (mode + ".cfg")
    check(sha(cfg) == plan["configs"][mode], "mode config changed")
    producer = [sys.executable, "-B", str(ROOT / "campaign.py"), "feed", window, str(folder)]
    sim = [str(BINARY), str(PIPE), str(cfg), "-", str(folder / "output.json")]
    span = expected["job"]["end"] - expected["job"]["warmup_begin"]
    env = {**os.environ, **ENV, "PIM_HOST_INSTRUCTION_LIMIT": str(span)}
    command = ["/bin/bash", "-o", "pipefail", "-c", shlex.join(producer) + " | " + shlex.join(sim)]
    runtime = monitored(command, folder / "sim.log", cg, env=env, state=folder / "runtime.json",
                        label=key(window, mode), reserve_bytes=RESERVE, timeout=float("inf"))
    evidence = read(folder / "input.json")
    check(evidence == expected["input"], "delivered input differs from registered capture and ROI")
    output = folder / "output.json"
    summary = read(output)["summary"]
    validate(summary, expected, mode)
    m = summary["measurement"]
    whole = summary["mmu"]
    row = dict(window=window, mode=mode, time=timestamp(), attempt=str(folder.relative_to(ROOT)), runtime=runtime,
               cycles=m["cycles"], measured=m["retired"], warmup=m["warmup_instructions"], pim=m["pim_instructions"],
               input_sha256=evidence["submitted_sha256"], layout_sha256=summary["physical_layout"]["layout_sha256"],
               output_sha256=sha(output), binary_sha256=PINNED["binary"], config_sha256=plan["configs"][mode],
               peak_active_walks=whole["peak_walkers"], peak_ptw_mshrs=whole["peak_ptw_mshrs"],
               peak_pte_lines=whole["peak_memory"], ptw_blocked_cycles=m["mmu"]["ptw_mshr_blocked_cycles"],
               leaf_releases=m["mmu"]["leaf_wait"]["release_count"])
    save(folder / "accepted.json", row)
    save(ROOT / "results" / (key(window, mode) + ".json"), row)


def process_start(pid):
    try:
        parts = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if parts[0] != "Z":
            return int(parts[19])
    except FileNotFoundError:
        pass
    return None


def initialized(row):
    if row.get("status") != "running" or process_start(row["pid"]) != row["start_ticks"]:
        return True
    log = ROOT / row["attempt"] / "sim.log"
    if log.is_file():
        with log.open("rb") as stream:
            return b"STAGE511_PROGRESS" in stream.read(32768)
    return False


def claim(lane, plan, state, identity):
    with (ROOT / "admission.lock").open("a+b") as admission:
        fcntl.flock(admission, fcntl.LOCK_EX)
        done = {p.stem for p in (ROOT / "results").glob("*.json")}
        failed = {p.stem for p in (ROOT / "failures").glob("*.json")}
        windows = plan["windows"]
        remaining = [(w, m) for w, row in windows.items() for m in row["modes"]
                     if key(w, m) not in done | failed and key(w, "baseline") not in failed]
        if not remaining:
            return ("complete" if len(done) == plan["planned"] else "incomplete"), None
        if available_memory() < ADMISSION:
            return "waiting_memory", None
        if any(not initialized(read(peer)) for peer in (ROOT / "lanes").glob("*.json") if peer != state):
            return "waiting_peer_init", None
        remaining.sort(key=lambda pair: (pair[0] in WEIGHTS) != (lane == "a"))
        for window, mode in remaining:
            if mode != "baseline" and key(window, "baseline") not in done:
                continue
            case = key(window, mode)
            lease = (ROOT / "locks" / case).open("a+b")
            try:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lease.close()
                continue
            # Another worker may have published its result since the directory scan.
            if ((ROOT / "results" / (case + ".json")).is_file() or
                (ROOT / "failures" / (case + ".json")).is_file()):
                lease.close()
                continue
            folder = ROOT / "attempts" / window / mode / str(time.time_ns())
            folder.mkdir(parents=True)
            save(state, dict(**identity, status="running", window=window, mode=mode,
                             attempt=str(folder.relative_to(ROOT)), time=timestamp()))
            return "running", (window, mode, folder, lease)
        return "waiting_peer", None


def worker(lane):
    cg = enter(unit(lane))
    check(os.sched_getaffinity(0) == {LANES[lane]} and int((cg / "memory.max").read_text()) == MEMORY_MAX,
          "worker quota, swap or CPU envelope")
    plan = read(ROOT / "plan.json")
    check(sha(BINARY) == PINNED["binary"] and sha(PIPE) == PINNED["pipeline"] and
          sha(Path(__file__)) == plan["driver_sha256"], "registered binary, pipeline or driver changed")
    state = ROOT / "lanes" / (lane + ".json")
    identity = dict(pid=os.getpid(), start_ticks=process_start(os.getpid()))
    while True:
        status, work = claim(lane, plan, state, identity)
        if work is None:
            save(state, dict(**identity, status=status, time=timestamp(), available=available_memory()))
            if status in ("complete", "incomplete"):
                return
            time.sleep(10)
            continue
        window, mode, folder, lease = work
        pause = 0
        try:
            run_case(window, mode, folder, plan, cg)
        except HostMemoryReserveReached as exc:
            save(folder / "interruption.json", dict(time=timestamp(), available=exc.available, reserve=RESERVE))
            pause = 60
        except Exception:
            evidence = dict(window=window, mode=mode, time=timestamp(),
                            attempt=str(folder.relative_to(ROOT)), error=traceback.format_exc())
            save(folder / "failure.json", evidence)
            save(ROOT / "failures" / (key(window, mode) + ".json"), evidence)
        finally:
            lease.close()
        save(state, dict(**identity, status="between_cases", time=timestamp()))
        if pause:
            time.sleep(pause)


def start():
    check(available_memory() >= ADMISSION, "admission memory below 33 GiB")
    plan = read(ROOT / "plan.json")
    names = {lane: unit(lane) for lane in LANES}
    for name in names.values():
        cmd = ["systemctl", "--user", "show", "-p", "LoadState", "--value", name + ".service"]
        check(subprocess.check_output(cmd, text=True).strip() == "not-found", "experiment unit already exists")
    for lane, name in names.items():
        subprocess.run(["systemd-run", "--user", "--unit=" + name, "-p", "CPUQuota=100%",
                        "-p", f"MemoryMax={MEMORY_MAX}", "-p", "MemorySwapMax=0", "-p", "LimitCORE=0",
                        "-p", f"LimitAS={128 * GIB}", "-p", "UMask=0077", "-p", "Nice=10",
                        "-p", "WorkingDirectory=" + str(ROOT), "/usr/bin/taskset", "-c", str(LANES[lane]),
                        "/usr/bin/python3", "-B", str(ROOT / "campaign.py"), "worker", lane], check=True)
    save(ROOT / "launch.json", dict(time=timestamp(), units=names, planned=plan["planned"],
         plan_sha256=sha(ROOT / "plan.json"), driver_sha256=sha(Path(__file__))))


def status():
    plan = read(ROOT / "plan.json")
    states = {}
    for lane in LANES:
        path = ROOT / "lanes" / (lane + ".json")
        if not path.is_file():
            continue
        row = read(path)
        row["worker_live"] = process_start(row["pid"]) == row["start_ticks"]
        if "attempt" in row:
            folder = ROOT / row["attempt"]
            progress = folder / "input-progress.json"
            runtime = folder / "runtime.json"
            log = folder / "sim.log"
            if progress.is_file():
                row["producer"] = read(progress)
            if runtime.is_file():
                info = read(runtime)
                row["pipeline_live"] = process_start(info["pid"]) == info["start_ticks"]
            if log.is_file():
                with log.open("rb") as source:
                    source.seek(max(0, log.stat().st_size - 32768))
                    for line in source:
                        if line.startswith(b"STAGE511_PROGRESS "):
                            row["progress"] = json.loads(line.split(b" ", 1)[1])
        states[lane] = row
    results = sorted(path.stem for path in (ROOT / "results").glob("*.json"))
    failures = {p.stem: read(p)["error"].strip().splitlines()[-1] for p in (ROOT / "failures").glob("*.json")}
    print(json.dumps(dict(time=timestamp(), planned=plan["planned"], accepted=results, failures=failures,
                         available=available_memory(), lanes=states)))


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "prepare":
        preflight()
    elif command == "start":
        start()
    elif command == "worker":
        worker(args[0])
    elif command == "feed":
        feed(args[0], Path(args[1]))
    elif command == "status":
        status()
    else:
        raise SystemExit("use prepare, start, worker, feed, or status")
