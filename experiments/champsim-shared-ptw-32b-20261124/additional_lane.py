"""Add one host-core worker to the already registered shared-PTW campaign."""

import os
import subprocess
import sys
from pathlib import Path

import campaign

LANE = "c"
CPU = 22


def start():
    root = campaign.ROOT
    plan = campaign.read(root / "plan.json")
    campaign.check(root == campaign.SERVER_ROOT and campaign.sha(Path(campaign.__file__)) == plan["driver_sha256"],
                   "original campaign or plan changed")
    campaign.check(CPU in os.sched_getaffinity(0), "additional CPU unavailable")
    topology = Path("/sys/devices/system/cpu")
    siblings = (topology / f"cpu{CPU}/topology/thread_siblings_list").read_text()
    for peer in plan["cores"].values():
        campaign.check(siblings != (topology / f"cpu{peer}/topology/thread_siblings_list").read_text(),
                       "additional worker would share a physical core")
    for peer in plan["cores"]:
        state = campaign.read(root / "lanes" / (peer + ".json"))
        campaign.check(state["status"] == "running" and campaign.process_start(state["pid"]) == state["start_ticks"]
                       and campaign.initialized(state), "original workers must be past initialization")

    name = campaign.unit(LANE)
    existing = subprocess.check_output(["systemctl", "--user", "show", "-p", "LoadState", "--value",
                                        name + ".service"], text=True).strip()
    campaign.check(existing == "not-found", "additional worker already exists")
    available = campaign.available_memory()
    campaign.check(available >= max(campaign.ADMISSION, campaign.RESERVE + campaign.MEMORY_MAX),
                   "insufficient headroom for one more worker")
    subprocess.run(["systemd-run", "--user", "--unit=" + name, "-p", "CPUQuota=100%",
                    "-p", f"MemoryMax={campaign.MEMORY_MAX}", "-p", "MemorySwapMax=0", "-p", "LimitCORE=0",
                    "-p", f"LimitAS={128 * campaign.GIB}", "-p", "UMask=0077", "-p", "Nice=10",
                    "-p", "WorkingDirectory=" + str(root), "/usr/bin/taskset", "-c", str(CPU),
                    "/usr/bin/python3", "-B", str(Path(__file__).resolve()), "worker"], check=True)
    campaign.save(root / "additional-lane-launch.json", dict(time=campaign.timestamp(), lane=LANE, cpu=CPU,
                  unit=name, available_before=available, launcher_sha256=campaign.sha(Path(__file__)),
                  driver_sha256=plan["driver_sha256"], plan_sha256=campaign.sha(root / "plan.json")))


if __name__ == "__main__":
    campaign.LANES[LANE] = CPU
    command = sys.argv[1:]
    if command == ["start"]:
        start()
    elif command == ["worker"]:
        campaign.worker(LANE)
    elif command == ["status"]:
        campaign.status()
    else:
        raise SystemExit("use start, worker, or status")
