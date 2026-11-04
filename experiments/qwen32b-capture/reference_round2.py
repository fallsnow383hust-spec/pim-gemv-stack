"""Start the independently guarded reference on the retained, verified model."""
import hashlib
import json
import os
import resource
import signal
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import model_controller as guard
from reference_memory_probe import MODEL, REFERENCE, ROOT as OLD, sample


RUN = OLD.parent / "qwen32b-rss-20261103-v1"
UNIT = "pim-qwen32b-rss-20261103.service"
END = datetime.fromisoformat("2026-11-03T12:23:00+00:00").timestamp()
SCRIPT_DIR = Path(__file__).resolve().parent
SERVICE_STREAM = SCRIPT_DIR == OLD.parent / "qwen32b-timing-input-v4"
OBSERVE_TASK_RAM = SERVICE_STREAM or SCRIPT_DIR == OLD.parent / "qwen32b-timing-input-v3"
TIMING_ONLY = OBSERVE_TASK_RAM or SCRIPT_DIR in (OLD.parent / "qwen32b-timing-input-v1", OLD.parent / "qwen32b-timing-input-v2")
if TIMING_ONLY:
    from timing_profile import MODEL_SHA, PROFILE, RUN_NAME as PRIOR_TIMING_RUN, WINDOWS_RUN, SERVER_RAM_RUN, capture_plan, deadline_for
    RUN = SCRIPT_DIR
    UNIT = "pim-" + RUN.name + ".service"
    END = datetime.fromisoformat(deadline_for(RUN.name)).timestamp()
GIB = 1 << 30
RECEIPT = "resume1-model-receive-state.json"
HASHES = {
    RECEIPT: "ae57dc205e89a529b3834a247e493c5af732a3ebf6e99f414a48c5f14f4c5df8",
    "reference-build/stage510-decode": "04cbe439486dbcb660544eabd7a205a7b628564936757765411da41683d52e0f",
    "capture-build/stage513-decode": "a120c9b22f096770f1e1814b47faff17eb1e55d1bf6708e954ad5a0915c7adb1",
    "source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so": "41fb6faa3851bbf7fd42326b64972ed55478f38ef8de47e7cc2e86ada41219e0",
    "qwen32b-input-contract.json": "973b3d28c22c5c41d052e876410e0b559cfd8f35b67002d00168a4878e4348c9",
    "qwen32b-prompt.ids": "ec1d7535fd97ae214bbc43bcefaded707f26fd1dafe0a2d642650a81ad90f5b4",
    "qwen32b-teacher.ids": "ae256905fa54537d795e24602e4cec9a50034d35acaf29a078dd49fa249ad06f",
}


def size_used(path):
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def preflight():
    assert Path(__file__).resolve().parent == RUN and os.getuid() == os.geteuid() == 1001
    assert time.time() < END and not (RUN / ("capture.once" if TIMING_ONLY else "reference.once")).exists()
    auth = json.loads((RUN / "AUTHORIZATION.json").read_text())
    assert datetime.fromisoformat(auth["deadline_utc"]).timestamp()==END
    if TIMING_ONLY:
        assert auth["profile"] == PROFILE and auth["run_name"] == RUN.name and auth["max_capture_attempts"] == 1
        assert auth["server_gguf_sha256"] == MODEL_SHA and auth["system_unit"] == UNIT
        assert auth["server_gguf_inode"] == 17200158 and auth["server_gguf_bytes"] == 65535969216
        prior_unit = subprocess.check_output(["systemctl", "show", "pim-qwen32b-rss-20261103.service",
                                              "-p", "ActiveState", "--value"], text=True).strip()
        assert prior_unit == "inactive", "previous capture service not closed"
        if RUN.name == WINDOWS_RUN or OBSERVE_TASK_RAM:
            assert auth["windows_receiver_ram_policy"] == "observe_only" and auth["selected_only"] is True
            assert subprocess.check_output(["systemctl", "show", "pim-" + PRIOR_TIMING_RUN + ".service",
                                            "-p", "ActiveState", "--value"], text=True).strip() == "inactive"
        if OBSERVE_TASK_RAM:
            assert auth["server_task_ram_policy"] == "observe_only" and auth["host_available_min_gib"] == 32
            assert (auth["server_memory_high"], auth["server_memory_max"], auth["server_swap_max_bytes"]) == ("max", "max", 0)
            assert subprocess.check_output(["systemctl", "show", "pim-" + WINDOWS_RUN + ".service",
                                            "-p", "ActiveState", "--value"], text=True).strip() == "inactive"
            previous_failure = OLD.parent / (SERVER_RAM_RUN if SERVICE_STREAM else WINDOWS_RUN) / "qwen32b-capture/failure.json"
            assert hashlib.sha256(previous_failure.read_bytes()).hexdigest() == auth["prior_failure_sha256" if SERVICE_STREAM else "previous_capture_failure_sha256"]
        if SERVICE_STREAM:
            assert auth["user_reply"]=="同意新开 8 小时，先排障再采集" and auth["transport_mode"]=="service-loopback-v1"
            assert subprocess.check_output(["systemctl","show","pim-"+SERVER_RAM_RUN+".service",
                                            "-p","ActiveState","--value"],text=True).strip()=="inactive"
            secret=(RUN/"transport-secret.bin").read_bytes()
            assert len(secret)==32 and hashlib.sha256(secret).hexdigest()==auth["transport_token_sha256"]
    else:
        assert auth["user_reply"] == "同意新开 8 小时"
    for name, digest in HASHES.items():
        if TIMING_ONLY and name == "reference-build/stage510-decode":
            continue
        assert hashlib.sha256((OLD / name).read_bytes()).hexdigest() == digest, name
    received = json.loads((OLD / RECEIPT).read_text())
    assert received["status"] == "verified" and received["path"] == str(MODEL)
    st = MODEL.lstat()
    assert stat.S_ISREG(st.st_mode) and (st.st_uid, st.st_nlink, int(st.st_mtime)) == (1001, 1, 1793669308)
    assert st.st_ino == auth["server_gguf_inode"] and st.st_size == received["bytes_received"] == auth["server_gguf_bytes"]
    assert received["sha256"] == auth["server_gguf_sha256"]
    holders = subprocess.run(["/usr/bin/fuser", str(MODEL)], capture_output=True, timeout=12)
    assert holders.returncode == 1 and not holders.stdout.strip() and not holders.stderr.strip(), "model in use or fuser unavailable"
    if TIMING_ONLY and (RUN.name == WINDOWS_RUN or OBSERVE_TASK_RAM):
        # The closed model and reference roots were accounted for at the v1 preflight.
        # Use that receipt and stat only v1's small sidecars; it held no model or trace.
        assert auth["closed_model_reference_bytes"] == 65847703797
        old_bytes = auth["closed_model_reference_bytes"] + size_used(OLD.parent / PRIOR_TIMING_RUN)
        if OBSERVE_TASK_RAM:
            old_bytes += size_used(OLD.parent / WINDOWS_RUN)
        if SERVICE_STREAM:
            old_bytes += size_used(OLD.parent / SERVER_RAM_RUN)
    else:
        old_bytes = size_used(OLD)
        if TIMING_ONLY:
            old_bytes += size_used(OLD.parent / "qwen32b-rss-20261103-v1")
    disk = os.statvfs(RUN)
    assert old_bytes + size_used(RUN) + (64 << 20) < 64 * GIB
    assert disk.f_bavail * disk.f_frsize >= 32 * GIB + (64 << 20)
    return old_bytes


def command():
    lifetime = int(END - time.time())
    assert lifetime > 0
    properties = ["NoNewPrivileges=yes", "MemoryAccounting=yes",
                  "MemoryHigh=infinity" if OBSERVE_TASK_RAM else "MemoryHigh=6G",
                  "MemoryMax=infinity" if OBSERVE_TASK_RAM else "MemoryMax=7G",
                  "MemorySwapMax=0", "CPUAffinity=2", "LimitAS=137438953472", "LimitCORE=0",
                  "TasksMax=64", "KillMode=control-group", "TimeoutStopSec=4", "OOMPolicy=kill",
                  "Restart=no", f"RuntimeMaxSec={lifetime}", f"WorkingDirectory={RUN}"]
    args = ["/usr/bin/systemd-run", "--system", "--unit=" + UNIT, "--collect", "--service-type=exec", "--uid=1001", "--gid=1001"]
    for prop in properties:
        args.extend(["-p", prop])
    return args + ["/usr/bin/python3", "-B", str(RUN / "reference_round2.py"), "--service"]


def diagnose(done, launch):
    with (RUN / "reference-memory.jsonl").open("x", buffering=1) as out:
        while not done.is_set():
            if launch.is_file():
                try:
                    row = sample(launch)
                except (OSError, RuntimeError, ValueError) as exc:
                    row = {"at": time.time(), "probe_error": str(exc)}
                out.write(json.dumps(row) + "\n")
            done.wait(0.5)


def await_capture(common):
    guard.PHASE = "waiting_selected_receiver" if TIMING_ONLY else "waiting_independent_reference_acceptance"
    request_path = RUN / "capture-request.json"
    while not request_path.exists():
        guard.snapshot()
        time.sleep(1)
    request = json.loads(request_path.read_text())
    assert request["scope"] == (PROFILE if TIMING_ONLY else "first_sampled_input_no_formal_timing_matrix")
    assert request["model_sha256"] == json.loads((RUN / "AUTHORIZATION.json").read_text())["server_gguf_sha256"]
    assert request["compatibility_preservation_passed"] is True
    if TIMING_ONLY:
        assert request["invocation_id"] == os.environ["INVOCATION_ID"] and request["run_name"] == RUN.name
    else:
        assert request["strict_cpu_pim_numeric_failure_preserved"] is True
        for n in ("workload.json", "routing.json", "logits.f32"):
            p = RUN / "qwen32b-reference" / n
            assert p.is_file() and 0 < p.stat().st_size < 64 << 20
            assert hashlib.sha256(p.read_bytes()).hexdigest() == request["reference_sha256"][n]
    dest = RUN / "qwen32b-first-v1"
    if SERVICE_STREAM:
        connected=json.loads((RUN/"transport-connected.json").read_bytes())
        assert connected["controller_pid"]==os.getpid() and connected["invocation_id"]==os.environ["INVOCATION_ID"]
    else:
        bridge = json.loads((dest / "bridge-identity.json").read_text())
        actual = guard.proc(bridge["pid"])
        assert actual and all(actual[k] == bridge[k] for k in ("pid", "sid", "pgid", "start_ticks", "command"))
        assert os.sched_getaffinity(bridge["pid"]) == {2} and str(dest) in actual["command"]
    assert stat.S_ISFIFO((dest / "selected.fifo").lstat().st_mode)
    os.environ["PIM_STAGE512_NATIVE_GEMV"] = "1"
    if TIMING_ONLY:
        plan = capture_plan(RUN.name)
        # This is the actual exec argv; the reviewable plan and dispatched
        # command share one definition. Keep the real host control flow.
        argv = plan["capture_argv"]
        for name in plan["unset_env"]:
            os.environ.pop(name, None)
    else:
        pin = "/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin"
        tool = OLD / "source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so"
        argv = [pin, "-t", tool, "-native_boundaries", "1", "-sample_layers", "64", "-inventory_output",
                dest / "inventory.json", "-t", "4000000000", "-o", dest / "selected.fifo", "-marker_output",
                dest / "markers.jsonl", "--", OLD / "capture-build/stage513-decode", *common, "--traced",
                "--output", dest / "workload.json", "--routing-output", dest / "routing.json",
                "--final-logits-output", dest / "final-logits.f32"]
    guard.run("qwen32b-capture", argv, min(21600, END - time.time()))
    guard.save("capture-exit.json", dict(status="exited_zero_pending_independent_acceptance", at=time.time()))


def run_reference(old_bytes):
    cgpath = "/system.slice/" + UNIT
    assert Path("/proc/self/cgroup").read_text().strip() == "0::" + cgpath
    assert os.sched_getaffinity(0) == {2} and resource.getrlimit(resource.RLIMIT_AS) == (128 * GIB, 128 * GIB)
    guard.ROOT, guard.CG, guard.DEADLINE = RUN, Path("/sys/fs/cgroup" + cgpath), END
    base_snapshot = guard.snapshot
    transport=None

    def snapshot(storage=False):
        result = base_snapshot(storage, observe_task_ram=True) if OBSERVE_TASK_RAM else base_snapshot(storage)
        if transport is not None:transport.check()
        if storage:
            assert result["new_persistent_bytes"] + old_bytes < 64 * GIB
        return result

    guard.snapshot = snapshot
    initial = snapshot(True)
    signal.setitimer(signal.ITIMER_REAL, max(0.001, END - time.time()))
    with (RUN / ("capture.once" if TIMING_ONLY else "reference.once")).open("x") as lock:
        lock.write(str(os.getpid()))
    guard.save("controller-identity.json", dict(identity=guard.proc(os.getpid()), cgroup=cgpath, before=initial))
    if TIMING_ONLY:
        if SERVICE_STREAM:
            from service_transport import ServiceTransport
            transport=ServiceTransport(RUN/"qwen32b-first-v1",END,(RUN/"transport-secret.bin").read_bytes(),
                                       dict(controller_pid=os.getpid(),invocation_id=os.environ["INVOCATION_ID"]))
        threading.Thread(target=guard.watcher, daemon=True).start()
        try:
            await_capture([])
            if transport is not None:transport.finish()
        finally:
            guard.STOP.set()
            if transport is not None:transport.close()
        return
    # Advise only the retained file. Do not touch global caches or read GGUF payload.
    with MODEL.open("rb", buffering=0) as model:
        assert os.fstat(model.fileno()).st_ino == 17200158
        os.posix_fadvise(model.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    guard.save("cache-advice.json", dict(at=time.time(), inode=17200158, advice="POSIX_FADV_DONTNEED"))
    d = RUN / "qwen32b-reference"
    common = ["--model", MODEL, "--prompt-token-ids", OLD / "qwen32b-prompt.ids",
            "--teacher-forcing-file", OLD / "qwen32b-teacher.ids", "--expected-prompt-tokens", "55",
            "--warmup", "1", "--measured", "1", "--kv-cache-f32"]
    argv = [REFERENCE, *common, "--output", d / "workload.json",
            "--routing-output", d / "routing.json", "--logits-output", d / "logits.f32"]
    os.environ["PIM_STAGE512_NATIVE_GEMV"] = "0"
    for name in ("PIM_STAGE512_VERIFY_GEMV", "PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT"):
        os.environ.pop(name, None)
    diag_done = threading.Event()
    thread = threading.Thread(target=diagnose, args=(diag_done, d / "launch.json"), daemon=True)
    threading.Thread(target=guard.watcher, daemon=True).start()
    thread.start()
    try:
        guard.run("qwen32b-reference", argv, min(7200, END - time.time()))
        diag_done.set()
        thread.join(timeout=2)
        guard.save("reference-exit.json", dict(status="exited_zero_pending_independent_acceptance", at=time.time()))
        await_capture(common)
    finally:
        diag_done.set()
        guard.STOP.set()
        thread.join(timeout=2)


def main(mode):
    old_bytes = preflight()
    if mode == "--service":
        run_reference(old_bytes)
        return
    state = subprocess.check_output(["systemctl", "show", UNIT, "-p", "LoadState", "--value"], text=True)
    assert state.strip() == "not-found", "system unit already exists"
    args = command()
    if mode == "--check":
        print(json.dumps(dict(unit=UNIT, used_bytes_old=old_bytes, deadline=END, args=args)))
    else:
        sudo = ["/usr/bin/sudo"] + (["-n"] if mode == "--start-noninteractive" else [])
        subprocess.run([*sudo, "--", *args], check=True)


if __name__ == "__main__":
    assert len(sys.argv) == 2 and sys.argv[1] in ("--service", "--check", "--start", "--start-noninteractive")
    try:
        main(sys.argv[1])
    except Exception as exc:
        if sys.argv[1] == "--service" and RUN == Path(__file__).resolve().parent:
            with (RUN / f"failure-{time.time_ns()}.json").open("x") as out:
                json.dump(dict(error=repr(exc), at=time.time()), out)
        raise
