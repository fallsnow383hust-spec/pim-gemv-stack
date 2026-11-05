"""Read-only scheduling check for a possible later attempt of the last 64 GiB baseline.

This cannot launch a job. The 32 GiB host floor inside the frozen run is unchanged.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess

REPO = Path(__file__).resolve().parents[2]
REPORT = REPO / "reports/qwen32b-replay-final-20261105"
PRIOR = [REPO / "reports" / n / "accepted" for n in
         ("qwen32b-replay-20261104", "qwen32b-replay-continuation-20261104")]
GIB = 1 << 30
RESERVE = 32 * GIB
VARIATION = 2 * GIB
TIME_FOR_RUN_AND_AUDIT = 45 * 60


def read_json(path):
    raw = path.read_bytes()
    assert len(raw) < 1024 * 1024, path
    return json.loads(raw.decode("utf-8-sig")), hashlib.sha256(raw).hexdigest()


def historical_peaks():
    manifest, _ = read_json(REPORT / "continuation.json")
    names = manifest["completed"]
    assert len(set(names)) == len(names) == 13 and "head_tail-warm4" not in names
    peaks = {}
    for name in names:
        paths = [root / name / "resource-audit.json" for root in PRIOR]
        [path] = [p for p in paths if p.is_file()]
        sample, digest = read_json(path)
        assert sample["status"] == "passed_sampled_resources" and sample["max_swap"] == 0
        peaks[name] = dict(rss_bytes=sample["max_task_rss"], samples=sample["samples"],
                           receipt=path.relative_to(REPO).as_posix(), receipt_sha256=digest)
    return peaks


def assess(samples, peaks, deadline):
    peak = max(x["rss_bytes"] for x in peaks.values())
    threshold = ((RESERVE + peak + VARIATION + GIB - 1) // GIB) * GIB
    assert len(samples) == 3 and all(r["available"] > 0 for r in samples)
    gaps = [b["mono"] - a["mono"] for a, b in zip(samples, samples[1:])]
    assert all(x >= 9.99 for x in gaps)
    memory = all(r["available"] >= threshold for r in samples)
    disk = all(r["disk_free"] >= RESERVE for r in samples)
    window = all(deadline-r["utc"] >= TIME_FOR_RUN_AND_AUDIT for r in samples)
    return dict(status="candidate_only" if memory and disk and window else "not_ready",
                can_launch=False, qualified_memory=memory, qualified_disk=disk, qualified_time=window,
                reserve_bytes=RESERVE, largest_measured_previous_rss_bytes=peak,
                scheduling_margin_bytes=VARIATION, recommended_start_available_bytes=threshold,
                deadline_utc=deadline, latest_candidate_utc=deadline-TIME_FOR_RUN_AND_AUDIT,
                samples=samples, intervals_seconds=gaps,
                caveat="Historical sample peaks inform scheduling, not a bound on the last case. "
                       "A candidate does not authorize a retry or change any resource guard.")


def observe():
    # No process listings, model/trace reads, elevated server identity, or service changes.
    code = """import json,os,time
from pathlib import Path
r='/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-final-20261105-v1'
rows=[]
for i in range(3):
    if i:time.sleep(10)
    free=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
    s=os.statvfs(r)
    rows.append(dict(utc=time.time(),mono=time.monotonic(),available=free,disk_free=s.f_bavail*s.f_frsize))
print(json.dumps(rows))
"""
    p = subprocess.run(["ssh", "-T", "-i", "C:/Users/feiya/.ssh/id_ed25519_codex_pim_server",
                        "-o", "BatchMode=yes", "-o", "ConnectTimeout=12",
                        "pim-server", "python3 -B -"], input=code.encode(), capture_output=True, timeout=45)
    assert p.returncode == 0, p.stderr.decode(errors="replace")[-800:]
    return json.loads(p.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--save", help="Fresh small JSON receipt name in the current report")
    args = parser.parse_args()
    if os.name == "nt":
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        if not kernel.SetProcessAffinityMask(kernel.GetCurrentProcess(), 1 << 2):
            raise OSError("could not bind the observation helper to CPU 2")
    peaks = historical_peaks()
    window, _ = read_json(REPORT / "activation-window.json")
    assert window["deadline_utc"] - window["start_utc"] == 7200
    deadline = window["deadline_utc"]
    if args.check:
        def sample(values, end):
            return [dict(utc=end-20+i*10, mono=100+i*10, available=x, disk_free=RESERVE)
                    for i, x in enumerate(values)]
        t = deadline - TIME_FOR_RUN_AND_AUDIT
        cut = assess(sample([100*GIB]*3, t), peaks, deadline)["recommended_start_available_bytes"]
        assert assess(sample([cut]*3,t),peaks,deadline)["status"]=="candidate_only"
        assert assess(sample([cut,cut-1,cut],t),peaks,deadline)["status"]=="not_ready"
        assert assess(sample([cut]*3,t+1),peaks,deadline)["status"]=="not_ready"
        assert not assess(sample([cut]*3,t),peaks,deadline)["can_launch"]
        print(f"PASS: {len(peaks)} prior resource receipts; {cut//GIB} GiB scheduling estimate; memory/time boundaries.")
        return
    if args.save:
        assert Path(args.save).name == args.save and args.save.startswith("readiness-") and args.save.endswith(".json")
        assert not (REPORT / args.save).exists()
    result = assess(observe(), peaks, deadline)
    result["scope"] = "read-only, no formal run or scheduler; 13 accepted resource receipts only"
    result["previous_case_peaks"] = peaks
    if args.save:
        with (REPORT / args.save).open("x", encoding="utf-8") as f:
            json.dump(result,f,indent=2);f.write("\n")
    print(json.dumps({k: result[k] for k in ["status","qualified_memory","qualified_disk","qualified_time",
                                             "recommended_start_available_bytes","samples"]}))


if __name__ == "__main__":
    main()
