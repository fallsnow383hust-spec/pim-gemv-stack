"""Qualify and measure a matrix-only L1 Oracle on the accepted layer-001 input."""

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

GIB = 2**30
WINDOW = "layer-001"
BAND = "pim_matrix_l1_hit 1\n"
ENVIRONMENT = {
    "LD_PRELOAD": "/usr/lib/x86_64-linux-gnu/libjemalloc.so.2",
    "MALLOC_CONF": "narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0",
    "PIM_HOST_ASYNC_TRACE": "0",
    "PIM_HOST_TYPED_TRACE": "0",
}


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def available():
    return next(int(row.split()[1]) * 1024 for row in Path("/proc/meminfo").read_text().splitlines()
                if row.startswith("MemAvailable:"))


def run(command, log, env, reserve, deadline):
    with log.open("x") as output:
        child = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT, env=env,
                                 start_new_session=True)
        try:
            while child.poll() is None:
                if available() < reserve:
                    raise RuntimeError("Host memory reserve during ChampSim replay")
                if time.monotonic() >= deadline:
                    raise TimeoutError("ChampSim replay wall limit")
                time.sleep(1)
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode, command)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, 15)
                try:
                    child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, 9)
                    child.wait()


def check_scope(summary):
    assert summary["status"] == "passed"
    assert summary["mmu_final_occupancy"] == [0] * 5
    assert summary["memory_hierarchy"]["pte_issued"] == summary["memory_hierarchy"]["pte_completed"]
    owners = summary["measurement"]["translation_accounting"]["by_owner"]
    matrix = owners["pim_matrix"]["l1"]
    assert matrix["probes"] == matrix["effective_hits"] > 0
    assert matrix["oracle_resolved_misses"] > 0 and matrix["tag_lookups"] == matrix["probes"]
    for owner in ("cpu", "pim_vector", "pim_other", "prefetch"):
        assert owners[owner]["l1"]["oracle_resolved_misses"] == 0
    assert owners["pim_vector"]["l1"]["probes"] > 0
    return {owner: row["l1"] for owner, row in owners.items()}


def gate(args, case, env, cfg):
    reference = args.qualification / "qualification"
    for mode in ("baseline", "release", "matrix"):
        oracle = mode == "matrix"
        control = "baseline" if oracle else mode
        orig_cfg = reference / f"{control}-shared.cfg"
        config = cfg if oracle else orig_cfg
        output = case / f"{mode}.json"
        command = [str(args.binary), str(args.pipeline), str(config), str(args.short_trace),
                   str(output)]
        run(command, case / f"{mode}.log", env, 32 * GIB, time.monotonic() + 180)
        summary = read(output)["summary"]
        if oracle:
            scope = check_scope(summary)
        else:
            assert summary == read(reference / f"{mode}-shared.json")["summary"], mode
    return dict(accepted=True, closed_oracle_controls=["baseline", "release"], matrix_scope=scope)


def full(args, case, env, cfg):
    assert read(args.output / "gate/result.json")["accepted"]
    plan = read(args.campaign / "plan.json")["windows"][WINDOW]
    job = plan["job"]
    expected = plan["input"]
    count = job["end"] - job["warmup_begin"]
    env["PIM_HOST_INSTRUCTION_LIMIT"] = str(count)
    output = case / "output.json"
    # Use the frozen sampled feeder itself. The old campaign CLI admits only
    # the original four mode directories and cannot allocate the new Oracle.
    producer = [sys.executable, "-B", "-c", (
        "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
        "from campaign import STRATA, sampled_tools; _, replay = sampled_tools(); "
        "replay('layer-001-warm1', source_dir=STRATA, evidence_dir=Path(sys.argv[2]))"
    ), str(args.campaign), str(case)]
    sim = [str(args.binary), str(args.pipeline), str(cfg), "-", str(output)]
    run(["/bin/bash", "-o", "pipefail", "-c", shlex.join(producer) + " | " + shlex.join(sim)],
        case / "run.log", env, 16 * GIB, time.monotonic() + 7200)
    delivered = read(case / "input.json")
    assert delivered == expected
    summary = read(output)["summary"]
    assert summary["physical_layout"] == plan["layout"]
    assert summary["bounded_backend"]["config"] == plan["backend"]
    scope = check_scope(summary)
    measured = summary["measurement"]
    assert measured["retired"] == 8094371 and measured["pim_instructions"] == 476160
    assert measured["warmup_instructions"] == 19027196
    return dict(accepted=True, cycles=measured["cycles"], measured=measured["retired"],
                pim=measured["pim_instructions"], warm=measured["warmup_instructions"],
                input_sha256=delivered["submitted_sha256"],
                layout_sha256=summary["physical_layout"]["layout_sha256"],
                output_sha256=sha(output), matrix_scope=scope)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "pipeline", "short-trace", "qualification", "campaign", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--mode", choices=("gate", "full"), required=True)
    parser.add_argument("--attempt")
    args = parser.parse_args()
    assert available() >= 33 * GIB
    if args.attempt:
        assert args.mode == "full" and args.attempt.isdecimal()
    name = f"full-{args.attempt}" if args.attempt else args.mode
    case = args.output / name
    case.mkdir(exist_ok=False)
    baseline = args.campaign / "configs/baseline.cfg"
    cfg = case / "matrix.cfg"
    cfg.write_bytes(baseline.read_bytes() + BAND.encode())
    env = os.environ | ENVIRONMENT
    started = time.monotonic()
    result = {"accepted": False}
    try:
        result.update((gate if args.mode == "gate" else full)(args, case, env, cfg))
    except BaseException as error:
        result["error"] = repr(error)
        raise
    finally:
        result.update(binary_sha256=sha(args.binary), config_sha256=sha(cfg),
                      wall_seconds=time.monotonic() - started)
        (case / "result.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
