"""Run the four paired native FS lanes using the already validated 32B binary."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

GIB = 1 << 30
ROOT = Path.home() / "projects/pim-gemv-gem5-g1/fs-qwen72-layer-20261201-v1"
OLD = ROOT.parent / "fs-qwen32-layer-20261127-v1"
ASSET = ROOT / "assets"
GEM5 = OLD / "gem5.opt"
BIN_HASH = "9860edba2e641b8b4230e6d7b424ad740766e5692b8f8cdc0e75f6b37e70a0a5"
KERNEL = ROOT.parent / "fs-leaf-handoff-20261125-v1/assets/vmlinux-5.4.49"
ASM = ROOT.parent / "fs-qwen32-gemv-pwq4-20261125-v1/assets/gemv-fs.S"
LANES = {"B0": 16, "C0": 18, "P0": 20, "X0": 22}
sys.path.insert(0, str(ROOT / "tools"))
from run_fs_leaf_handoff import sha
from run_fs_qwen32_layer import verify


def save(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n")
    temp.replace(path)


def memory_available():
    return next(int(line.split()[1]) * 1024 for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:"))


def prepare():
    build = ROOT / "tools/build_fs_qwen72_layer.py"
    subprocess.run([sys.executable, build, "guest", "--output", ASSET, "--guest",
                    ROOT / "workloads/fs_qwen32_layer.c", "--assembly", ASM], check=True)
    gate = ROOT / "host-reference.c"
    shutil.copyfile(OLD / "host-reference-gate-v2.c", gate)
    subprocess.run(["gcc", "-O2", "-msse2", "-ffp-contract=off", "-fno-math-errno",
                    "-I", str(ASSET), gate, "-lm", "-o", ROOT / "host-reference"], check=True)
    with (ROOT / "host-reference.log").open("x") as log:
        subprocess.run([ROOT / "host-reference"], cwd=ROOT, stdout=log, check=True)
    for profile in LANES:
        old_output = OLD / f"formal-{profile}"
        checked = verify(old_output, profile)
        previous = json.loads((old_output / "result.json").read_text())
        assert checked["cycles"] == previous["cycles"] and checked["walker"] == previous["walker"]
    save(ROOT / "qualification.json", {"32B_archived_profiles_reviewed": list(LANES),
         "host_reference": (ROOT / "host-reference.log").read_text().splitlines(),
         "host_reference_source_sha256": sha(gate), "binary_sha256": sha(GEM5)})


def cgroup_counts():
    group = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().split("::")[-1].strip().lstrip("/")
    events = dict(line.split() for line in (group / "memory.events").read_text().splitlines())
    return dict(events={k: int(v) for k, v in events.items()}, peak=int((group / "memory.peak").read_text()),
                limit=int((group / "memory.max").read_text()), swap_limit=int((group / "memory.swap.max").read_text()),
                cores=sorted(os.sched_getaffinity(0)))


def lane(profile, cap):
    unit = f"gem5-72b-layer-{profile.lower()}-{cap}g-20261201"
    out = ROOT / f"formal-{profile}-{cap}g"
    initial = cgroup_counts()
    assert initial["limit"] == cap * GIB and initial["swap_limit"] == 0 and initial["cores"] == [LANES[profile]]
    cmd = [sys.executable, ROOT / "tools/run_fs_qwen32_layer.py", "--profile", profile, "--output", out,
           "--layer-model", "72B", "--assets", ASSET, "--config", ROOT / "configs/fs_qwen32_gemv_pwq4.py",
           "--kernel", KERNEL, "--binary", GEM5, "--binary-sha256", BIN_HASH, "--unit", unit,
           "--reserve-gib", "16"]
    try:
        subprocess.run(cmd, check=True)
    finally:
        save(ROOT / f"memory-{profile}-{cap}g.json", cgroup_counts())


def run_profile(profile):
    for cap in (2, 3):
        out = ROOT / f"formal-{profile}-{cap}g"
        if out.exists():
            raise FileExistsError(out)
        unit = f"gem5-72b-layer-{profile.lower()}-{cap}g-20261201"
        cmd = ["systemd-run", "--user", "--wait", "--pipe", "--unit=" + unit,
               f"--property=MemoryMax={cap}G", "--property=MemorySwapMax=0", "--property=CPUQuota=100%",
               "--property=RuntimeMaxSec=7300", "--property=OOMPolicy=continue",
               "taskset", "-c", str(LANES[profile]), sys.executable, Path(__file__).resolve(),
               "--lane", profile, "--cap", str(cap)]
        with (ROOT / f"unit-{profile}-{cap}g.log").open("x") as log:
            proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
        result = out / "result.json"
        if proc.returncode == 0:
            assert json.loads(result.read_text())["accepted"]
            return out
        mem = ROOT / f"memory-{profile}-{cap}g.json"
        hit = mem.exists() and json.loads(mem.read_text())["events"]["oom_kill"] > 0
        status = subprocess.run(["systemctl", "--user", "show", unit, "-p", "Result"], capture_output=True, text=True)
        if cap == 3 or not (hit or status.stdout.strip() == "Result=oom-kill"):
            raise RuntimeError(f"{profile} failed at {cap} GiB, see unit and simulation logs")
    raise AssertionError(profile)


def campaign(await_assets=False):
    if await_assets:
        deadline = time.monotonic() + 7200
        while not (ASSET / "payload.json").is_file():
            if time.monotonic() >= deadline:
                raise TimeoutError("72B input transfer")
            time.sleep(5)
    assert memory_available() >= 28 * GIB and shutil.disk_usage(ROOT).free > 32 * GIB
    if not (ROOT / "qualification.json").exists():
        prepare()
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {profile: pool.submit(run_profile, profile) for profile in LANES}
        outputs = {key: job.result() for key, job in jobs.items()}
    assets = json.loads((ASSET / "assets.json").read_text())
    rows = {}
    for profile, out in outputs.items():
        row = verify(out, profile, "72B")
        launch = json.loads((out / "launch.json").read_text())
        assert launch["input_sha256"] == assets["files"] and launch["binary_sha256"] == BIN_HASH
        row["directory"] = out.name
        row["input_ready_tick"] = json.loads((out / "fs-exit.json").read_text())["events"][0]["tick"]
        row["hashes"] = {name: sha(out/name) for name in ("stats.txt", "pim-roi.json", "pim-warmup.json",
                         "result.json", "config.ini", "launch.json", "fs-exit.json")}
        rows[profile] = row
    assert len({v["input_ready_tick"] for v in rows.values()}) == 1
    for row in rows.values():
        row["cycles_saved"] = rows["B0"]["cycles"] - row["cycles"]
        row["speedup"] = rows["B0"]["cycles"] / row["cycles"]
        row["cycle_reduction_percent"] = 100 * row["cycles_saved"] / rows["B0"]["cycles"]
    save(ROOT / "paired-review.json", dict(scope=assets["scope"], guest_memory_mib=2048,
         host_reserve_gib=16, disk_reserve_gib=32, binary_sha256=BIN_HASH, config_sha256=sha(ROOT/"configs/fs_qwen32_gemv_pwq4.py"),
         kernel_sha256=sha(KERNEL), assets=assets, profiles=rows))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lane", choices=LANES)
    ap.add_argument("--cap", type=int, choices=(2, 3))
    ap.add_argument("--await-assets", action="store_true")
    args = ap.parse_args()
    if args.lane:
        lane(args.lane, args.cap)
    else:
        campaign(args.await_assets)
