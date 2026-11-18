"""Run independent fresh 32B cases with kernel-owned claims and matched trace receipts."""
import fcntl
import inspect
import os
import shlex
import sys
import time
import traceback
from pathlib import Path

from profiles import (ALLOC_ENV, BASE_RUN, BINARY, CASES, FORMER, ROOT, WEIGHTS,
                      WINDOWS, check, config_paths, profile, read, sha, verify_summary)

SHARED = Path("/tmp/pim-four-oracle-shared-20261117")
sys.path.extend([str(FORMER), str(SHARED), str(BASE_RUN)])
from ram_workspace import GIB, HostMemoryReserveReached, available_memory, enter, monitored, save, timestamp
from strata_campaign import inspect_case, reference_jobs
from strata_feed import feed

LANES = {"a": 14, "b": 16, "c": 20}
LAUNCH = 33 * GIB
RESERVE = 16 * GIB


def result_path(window, case):
    return ROOT / "results" / (window + "--" + case + ".json")


def is_live(row):
    try:
        stat = Path(f"/proc/{row['pid']}/stat").read_text().rsplit(")", 1)[1].split()
        return stat[0] != "Z" and int(stat[19]) == row["start_ticks"]
    except (FileNotFoundError, ProcessLookupError):
        return False


def stable_peer(row):
    if row.get("status") != "running" or not is_live(row):
        return True
    log = ROOT / row["attempt"] / "sim.log"
    if not log.exists():
        return False
    with log.open("rb") as stream:
        return b"STAGE511_PROGRESS" in stream.read(32768)


def choose(lane, state, identity):
    # Serialize admission through initialization. A per-case flock survives only while its worker lives.
    with (ROOT / "admission.lock").open("a+b") as admission:
        fcntl.flock(admission, fcntl.LOCK_EX)
        done = {p.stem for p in (ROOT / "results").glob("*.json")}
        failed = {p.stem for p in (ROOT / "failures").glob("*.json")}
        finished = done | failed
        if len(done) == len(WINDOWS) * len(CASES):
            return "complete", None
        if all(f"{w}--{c}" in finished or (w+"--baseline") in failed for w in WINDOWS for c in CASES):
            return "incomplete", None
        avail = available_memory()
        if avail < LAUNCH:
            return "waiting_memory", None
        for peer in (ROOT / "lanes").glob("*.json"):
            if peer != state and not stable_peer(read(peer)):
                return "waiting_peer_init", None
        for window in WINDOWS:
            for case in CASES:
                key = window + "--" + case
                if key in finished or (case != "baseline" and window + "--baseline" not in done):
                    continue
                lease = (ROOT / "locks" / key).open("a+b")
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    lease.close()
                    continue
                folder = ROOT / "attempts" / window / case / str(time.time_ns())
                folder.mkdir(parents=True)
                row = dict(status="running", window=window, case=case, attempt=str(folder.relative_to(ROOT)),
                           accepted=len(done), time=timestamp(), available=avail, **identity)
                save(state, row)
                return "running", (window, case, folder, lease)
        return "waiting_peer", None


def run_case(window, case, folder, cg, build, jobs, controls):
    name = window + "-warm1"
    source_reference = BASE_RUN / name
    old_input = read(source_reference / "input.json")
    check(old_input["submitted_sha256"] == controls[name]["input_sha256"] and
          controls[name]["weight"] == WEIGHTS[window], "trace identity or sampling weight")
    original = read(source_reference / "output.json")["summary"]
    job = jobs[name]
    pipe, cfg = config_paths(case)
    cfg_fields = dict(line.split() for line in cfg.read_text().splitlines())
    check(all(cfg_fields[k] == v for k, v in {"memory_slots":"0", "memory_ports":"1",
          "merge_memory_lines":"1", "walk_ports":"1", "fill_ports":"1"}.items()), "invalid PTE path")
    sim = ["env", *(k+"="+v for k,v in ALLOC_ENV.items()), str(BINARY), str(pipe), str(cfg),
           "-", str(folder / "output.json")]
    feeder = [sys.executable, "-B", str(ROOT / "campaign.py"), "feed", window, case, str(folder)]
    env = {**os.environ, "PIM_HOST_ASYNC_TRACE":"0", "PIM_HOST_TYPED_TRACE":"0",
           "PIM_HOST_INSTRUCTION_LIMIT":str(job["end"]-job["warmup_begin"])}
    runtime = monitored(["/bin/bash", "-o", "pipefail", "-c", shlex.join(feeder)+" | "+shlex.join(sim)],
                        folder / "sim.log", cg, env=env, state=folder / "runtime.json",
                        label=name+"/"+case, reserve_bytes=RESERVE, timeout=float("inf"))
    submitted = read(folder / "input.json")
    check(submitted == old_input, "submitted bytes, ROI, or normalization changed")
    resources, _ = profile(case)
    metrics = inspect_case(folder, job, original["physical_layout"]["layout_sha256"],
                           **{k:v for k,v in resources.items() if k != "page_table_levels"})
    summary = read(folder / "output.json")["summary"]
    verify_summary(summary, case)
    check(summary["physical_layout"] == original["physical_layout"] and
          summary["bounded_backend"]["config"] == original["bounded_backend"]["config"], "backend or mapping changed")
    measured = summary["measurement"]
    workload = {k:measured[k] for k in ("warmup_instructions", "retired", "pim_instructions")}
    if case != "baseline":
        baseline = read(result_path(window, "baseline"))
        check(workload == baseline["workload"] and submitted["submitted_sha256"] == baseline["input_sha256"]
              and metrics["layout_sha256"] == baseline["layout_sha256"], "new baseline pairing mismatch")
    mmu = measured["mmu"]
    row = dict(window=window, case=case, weight=WEIGHTS[window], time=timestamp(), runtime=runtime,
               attempt=str(folder.relative_to(ROOT)), workload=workload, layout_sha256=metrics["layout_sha256"],
               cycles=measured["cycles"], peak_lines=summary["mmu"]["peak_memory"],
               pte_lines=mmu["memory_transactions"], pte_merges=mmu["memory_line_merges"],
               cache_refusals=mmu["memory_port_rejections"], pte_full_cycles=mmu["pte_memory_full_cycles"],
               leaf_releases=mmu["leaf_wait"]["release_count"], pte_latency=measured["memory_hierarchy"]["pte_latency_cycles"],
               input_sha256=submitted["submitted_sha256"], pipeline_sha256=sha(pipe), config_sha256=sha(cfg),
               binary_sha256=build["binary_sha256"], output_sha256=metrics["output_sha256"])
    save(folder / "accepted.json", row)
    save(result_path(window, case), row)


def worker(lane):
    check(lane in LANES and ROOT == Path("/tmp/pim-pte-downstream-32b-20261118"), "workspace or lane")
    cg = enter("pim-pte-downstream-32b-" + lane + "-20261118")
    check(os.sched_getaffinity(0) == {LANES[lane]} and int((cg/"memory.max").read_text()) == 20*GIB,
          "worker resource envelope")
    for directory in ("results","failures","locks","lanes"):
        (ROOT / directory).mkdir(exist_ok=True)
    build = read(ROOT / "build.json")
    check(build["status"] == "passed" and sha(BINARY) == build["binary_sha256"], "unverified binary")
    check({"source_dir","evidence_dir"} <= set(inspect.signature(feed).parameters) and
          {"pending_queue","walkers"} <= set(inspect.signature(inspect_case).parameters),
          "trace feeder or ROI checker version mismatch")
    check(sha(Path(inspect.getfile(feed))) == "f9519cbc0d60e9206adb1511ed9bcdb8e212a35f24fb616d103c0d09b045891b"
          and sha(Path(inspect.getfile(inspect_case))) == "4a34e40da8179fb366f749a65791e4199b5875160c2f9c36e7b222f1c420d0d5",
          "unrecognized frozen replay or validation script")
    controls, jobs = read(FORMER / "controls32.json"), reference_jobs()
    state = ROOT / "lanes" / (lane+".json")
    identity = dict(lane=lane, pid=os.getpid(), start_ticks=int(Path("/proc/self/stat").read_text().rsplit(")",1)[1].split()[19]))
    while True:
        status, work = choose(lane, state, identity)
        if work is None:
            save(state, dict(status=status, time=timestamp(), available=available_memory(), **identity))
            if status in ("complete", "incomplete"):
                return
            time.sleep(10)
            continue
        window, case, folder, lease = work
        pause = 0
        try:
            run_case(window, case, folder, cg, build, jobs, controls)
        except HostMemoryReserveReached as exc:
            save(folder/"interruption.json", dict(time=timestamp(),available=exc.available,reserve=RESERVE))
            pause = 40
        except Exception:
            failure = dict(window=window,case=case,time=timestamp(),attempt=str(folder.relative_to(ROOT)),
                           error=traceback.format_exc())
            save(folder/"failure.json",failure)
            save(ROOT/"failures"/(window+"--"+case+".json"),failure)
        finally:
            lease.close()
        save(state,dict(status="between_cases",time=timestamp(),**identity))
        if pause:
            time.sleep(pause)


if __name__ == "__main__":
    if sys.argv[1] == "feed":
        window, case, folder = sys.argv[2], sys.argv[3], Path(sys.argv[4]).resolve()
        check(window in WINDOWS and case in CASES and folder.name.isdecimal() and
              folder.parent == ROOT / "attempts" / window / case, "unexpected feeder destination")
        feed(window+"-warm1", source_dir=BASE_RUN, evidence_dir=folder)
    else:
        worker(sys.argv[1])
