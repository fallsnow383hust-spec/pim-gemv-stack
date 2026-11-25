"""Schedule independent full-length optimization cases during their baseline runs."""

import fcntl
import os
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import campaign

CORES = {"d": 24, "e": 26}
MEMORY_MAX = 17 * campaign.GIB
LOW_GATE_CORES = {"f": 18}
LOW_ADMISSION = 15 * campaign.GIB
LOW_MEMORY_MAX = 31 * campaign.GIB // 2


def limits(lane):
    if lane in LOW_GATE_CORES:
        return LOW_ADMISSION, LOW_MEMORY_MAX
    return campaign.ADMISSION, MEMORY_MAX


def claim(lane, plan, state, identity):
    root = campaign.ROOT
    with (root / "admission.lock").open("a+b") as admission:
        fcntl.flock(admission, fcntl.LOCK_EX)
        done = {p.stem for p in (root / "results").glob("*.json")}
        failed = {p.stem for p in (root / "failures").glob("*.json")}
        pending = [(window, mode)
                   for window, row in plan["windows"].items() for mode in row["modes"]
                   if campaign.key(window, mode) not in done | failed
                   and campaign.key(window, "baseline") not in failed]
        if not pending:
            return ("complete" if len(done) == plan["planned"] else "incomplete"), None
        admission, memory_max = limits(lane)
        if campaign.available_memory() < max(admission, campaign.RESERVE + memory_max):
            return "waiting_memory", None
        if any(not campaign.initialized(campaign.read(peer)) for peer in (root / "lanes").glob("*.json")
               if peer != state):
            return "waiting_peer_init", None
        for window, mode in pending:
            if not window.startswith("full-") or mode == "baseline":
                continue
            case = campaign.key(window, mode)
            with ExitStack() as lease:
                try:
                    # Keep the legacy suffix locked while older supplemental workers can still be active.
                    for lock in (case, case + ".lock"):
                        handle = lease.enter_context((root / "locks" / lock).open("a+b"))
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                if ((root / "results" / (case + ".json")).is_file() or
                    (root / "failures" / (case + ".json")).is_file() or
                    (root / "failures" / (campaign.key(window, "baseline") + ".json")).is_file()):
                    continue
                folder = root / "attempts" / window / mode / str(time.time_ns())
                folder.mkdir(parents=True)
                campaign.save(state, dict(**identity, status="running", window=window, mode=mode,
                                          attempt=str(folder.relative_to(root)), time=campaign.timestamp()))
                return "running", (window, mode, folder, lease.pop_all())
        return "waiting_peer", None


def start(cores, receipt):
    root = campaign.ROOT
    plan = campaign.read(root / "plan.json")
    prev = campaign.read(root / "additional-lane-launch.json")
    plan_hash = campaign.sha(root / "plan.json")
    campaign.check(root == campaign.SERVER_ROOT and plan_hash == prev["plan_sha256"]
                   and campaign.sha(Path(campaign.__file__)) == plan["driver_sha256"], "registered plan changed")
    topology = Path("/sys/devices/system/cpu")
    cpus = [*plan["cores"].values(), prev["cpu"], *cores.values()]
    if cores == LOW_GATE_CORES:
        earlier = campaign.read(root / "independent-lanes-launch.json")
        campaign.check(earlier["plan_sha256"] == plan_hash, "earlier supplemental plan changed")
        cpus.extend(earlier["cores"].values())
    siblings = [(topology / f"cpu{cpu}/topology/thread_siblings_list").read_text() for cpu in cpus]
    campaign.check(set(cpus) <= os.sched_getaffinity(0) and len(set(siblings)) == len(cpus),
                   "physical core bindings overlap or are unavailable")
    names = {lane: campaign.unit(lane) for lane in cores}
    for name in names.values():
        existing = subprocess.check_output(["systemctl", "--user", "show", "-p", "LoadState", "--value",
                                            name + ".service"], text=True).strip()
        campaign.check(existing == "not-found", "independent worker already exists")
    admission, memory_max = limits(next(iter(cores)))
    for lane, name in names.items():
        subprocess.run(["systemd-run", "--user", "--unit=" + name, "-p", "CPUQuota=100%",
                        "-p", f"MemoryMax={memory_max}", "-p", "MemorySwapMax=0", "-p", "LimitCORE=0",
                        "-p", f"LimitAS={128 * campaign.GIB}", "-p", "UMask=0077", "-p", "Nice=10",
                        "-p", "WorkingDirectory=" + str(root), "/usr/bin/taskset", "-c", str(cores[lane]),
                        "/usr/bin/python3", "-B", str(Path(__file__).resolve()), "worker", lane], check=True)
    campaign.save(root / receipt, dict(time=campaign.timestamp(), cores=cores, units=names,
                  memory_max=memory_max, admission=admission, reserve=campaign.RESERVE,
                  effective_admission=max(admission, campaign.RESERVE + memory_max),
                  plan_sha256=plan_hash, driver_sha256=plan["driver_sha256"],
                  launcher_sha256=campaign.sha(Path(__file__))))


if __name__ == "__main__":
    campaign.LANES["c"] = 22
    campaign.LANES.update(CORES)
    campaign.LANES.update(LOW_GATE_CORES)
    if sys.argv[1:] == ["start"]:
        start(CORES, "independent-lanes-launch.json")
    elif sys.argv[1:] == ["start-low-admission"]:
        start(LOW_GATE_CORES, "low-admission-launch.json")
    elif len(sys.argv) == 3 and sys.argv[1] == "worker" and sys.argv[2] in CORES | LOW_GATE_CORES:
        lane = sys.argv[2]
        _, campaign.MEMORY_MAX = limits(lane)
        campaign.claim = claim
        campaign.worker(lane)
    elif sys.argv[1:] == ["status"]:
        campaign.status()
    else:
        raise SystemExit("use start, start-low-admission, worker <lane>, or status")
