"""Gate and measure perfect-address PIM prefetch through the timed MMU."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time


ROOT = Path(__file__).resolve().parent
BINARY = ROOT / "pim_ooo"
INPUT = ROOT / "input-r2"
GIB = 2**30
CAP = 6 * GIB
RESERVE = 16 * GIB
PROFILES = {
    "baseline": None,
    "rolling": ("rolling", 8),
    "lead8": ("fixed", 8),
    "lead16": ("fixed", 16),
    "lead24": ("fixed", 24),
    "adaptive": ("adaptive", 24),
}
MMU = dict(l1_mshrs=8, stlb_mshrs=16, pending_queue=4, walkers=1,
           page_table_levels=4, ptw_concurrent_walks=4, ptw_mshr_size=4)
PINS = {
    "pipeline": "22645d00722e305edb10c5863919bd1d6f5b1ab943675c71aa1e25b49a3eca3b",
    "mmu": "93599f3de0055eac87f8297b061eb331aafd13a39782ee0145c9a7efcc93ebf9",
}
ENV = dict(LD_PRELOAD="/usr/lib/x86_64-linux-gnu/libjemalloc.so.2",
           MALLOC_CONF="narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0",
           PIM_HOST_ASYNC_TRACE="0", PIM_HOST_TYPED_TRACE="0")


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def available():
    return next(int(row.split()[1]) * 1024 for row in Path("/proc/meminfo").read_text().splitlines()
                if row.startswith("MemAvailable:"))


def setup():
    source = ROOT / "configs"
    pipeline_path = source / "champsim_pipeline_4level_itlb_4compute.json"
    mmu_path = source / "champsim_mmu_4level_shared_ptw_8_16.cfg"
    # Normalize working-copy CRLF without changing configuration semantics.
    pin = {name: hashlib.sha256(p.read_text().encode()).hexdigest()
           for name, p in (("pipeline", pipeline_path), ("mmu", mmu_path))}
    assert pin == PINS, pin
    configs = ROOT / "profiles"
    configs.mkdir(exist_ok=False)
    (configs / "shared.cfg").write_text(mmu_path.read_text())
    for name, policy in PROFILES.items():
        profile = read(pipeline_path)
        if policy:
            timing, depth = policy
            profile["translation_prefetch"].update(
                policy="perfect_pim_sequence", exact_timing=timing,
                distance=depth, suppress_known_pim_pages=False,
            )
        save(configs / f"{name}.json", profile)
    save(configs / "manifest.json", {
        "original": pin, "binary": sha(BINARY),
        "profile": {p.stem: sha(p) for p in configs.glob("*.json")},
    })


def validation(summary, profile, warm, retired, pim):
    assert summary["status"] == "passed" and summary["mmu_resources"] == MMU
    assert summary["mmu_final_occupancy"] == [0] * 5
    assert summary["mmu"]["final_ptw_mshrs"] == 0
    assert summary["instruction_translation"]["itlb_mshrs"] == 4
    assert summary["pte_path"] == "shared L1D/L2/LLC/DRAM hierarchy"
    memory = summary["memory_hierarchy"]
    assert memory["pte_issued"] == memory["pte_completed"] > 0
    m = summary["measurement"]
    assert (m["warmup_instructions"], m["retired"], m["pim_instructions"]) == (warm, retired, pim)
    stats = m["mmu"]
    counters = m["prefetch"]["event_counters"]
    owner = m["translation_accounting"]["by_owner"]
    pf = owner["prefetch"]
    p = pf["l1"]
    pred = m["prefetch"].get("perfect_pim_sequence")
    if profile == "baseline":
        assert not pred and counters["candidates"] == 0 and p["probes"] == 0
        assert stats["prefetch_walks"] == stats["prefetch_pte_references"] == 0
    else:
        assert pred["confirmed_demand"] == counters["candidates"] > 0
        assert pred["completed"] == counters["issued"] > 0 and pred["faults"] == 0
        assert p["tag_lookups"] > 0 and pf["l1"]["oracle_bypasses"] == 0
    return {
        "accepted": True, "cycles": m["cycles"], "measured": retired,
        "warmup": warm, "pim": pim, "layout": summary["physical_layout"],
        "backend": summary["bounded_backend"]["config"], "prefetch": counters,
        "oracle": pred, "prefetch_owner": pf, "matrix_translation": owner["pim_matrix"],
        "pim_translation": m["translation"]["pim"], "cpu_translation": m["translation"]["cpu"],
        "mmu": stats, "memory": m["memory_hierarchy"], "pipeline": m.get("pim_critical"),
    }


def cg_path():
    entry = Path("/proc/self/cgroup").read_text().splitlines()[0].split(":", 2)[2]
    return Path("/sys/fs/cgroup") / entry.lstrip("/")


def run(profile, source, folder, warm, retired, pim, cpu=None, *,
        validate_result=validation, cap=CAP, extra_env=None):
    assert available() >= RESERVE + cap
    manifest = read(ROOT / "profiles/manifest.json")
    binary = BINARY
    config = ROOT / f"profiles/{profile}.json"
    mmu = ROOT / "profiles/shared.cfg"
    assert sha(binary) == manifest["binary"] and sha(config) == manifest["profile"][profile]
    assert sha(mmu) == PINS["mmu"]
    if cpu is not None:
        cgroup = cg_path()
        assert os.sched_getaffinity(0) == {cpu}
        assert int((cgroup / "memory.max").read_text()) == cap
        assert int((cgroup / "memory.swap.max").read_text()) == 0
    folder.mkdir(parents=True, exist_ok=False)
    command = [str(binary), str(config), str(mmu), str(source), str(folder / "output.json")]
    save(folder / "launch.json", dict(command=command, cpu=cpu, reserve=RESERVE, cap=cap,
                                     config_sha256=sha(config), binary_sha256=sha(binary)))
    start = time.monotonic()
    result = {"accepted": False}
    try:
        with (folder / "sim.log").open("xb") as output:
            child = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT,
                                     env=os.environ | ENV | (extra_env or {}), start_new_session=True)
            try:
                while child.poll() is None:
                    if available() < RESERVE:
                        raise RuntimeError("host reserve violated")
                    if time.monotonic() - start > (270 if cpu is None else 10500):
                        raise TimeoutError("ChampSim measurement wall limit")
                    time.sleep(1)
                if child.returncode:
                    raise RuntimeError(f"ChampSim exited with {child.returncode}")
            finally:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
                    try:
                        child.wait(timeout=12)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
        result = validate_result(read(folder / "output.json")["summary"], profile, warm, retired, pim)
        result.update(output_sha256=sha(folder / "output.json"))
    except BaseException as error:
        result.update(error=repr(error))
        raise
    finally:
        if cpu is not None:
            result["cgroup_memory_peak"] = int((cg_path() / "memory.peak").read_text())
            result["cgroup_memory_events"] = (cg_path() / "memory.events").read_text()
        result.update(profile=profile, wall_seconds=time.monotonic() - start)
        save(folder / "result.json", result)


def gate():
    if not (ROOT / "profiles/manifest.json").exists():
        setup()
    results = ROOT / "gates-r3"
    for profile in PROFILES:
        run(profile, ROOT / "input/gate.jsonl.gz", results / profile, 32, 480, 480)
    # Attribution by original requester survives promotion when demand joins
    # an already outstanding prefetch. An individual variant may generate no
    # independent walks on a real trace, which is a valid experiment outcome.
    assert any(
        summary["prefetch_owner"]["completed_walks"] and
        sum(value for name, value in summary["prefetch_owner"]["pte_transactions"].items()
            if name in ("l1d", "l2", "llc", "dram"))
        for summary in (read(path) for path in results.glob("*/result.json"))
    )
    save(ROOT / "gate-pass.json", {"pass": list(PROFILES), "binary": sha(BINARY)})


def full(profile, cpu):
    assert sha(BINARY) == read(ROOT / "gate-pass.json")["binary"]
    prepared = read(INPUT / "input.json")
    source = INPUT / prepared["file"]
    assert sha(source) == prepared["sha256"]
    run(profile, source, ROOT / "formal" / profile, prepared["warmup"],
        prepared["measured"], prepared["counts"]["measured_pim"], cpu)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("gate")
    formal = commands.add_parser("full")
    formal.add_argument("--profile", required=True, choices=PROFILES)
    formal.add_argument("--cpu", type=int, required=True)
    args = parser.parse_args()
    if args.command == "gate":
        gate()
    else:
        full(args.profile, args.cpu)


if __name__ == "__main__":
    main()
