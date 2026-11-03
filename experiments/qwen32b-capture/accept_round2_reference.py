"""Independently check the downloaded second-round CPU reference and its resource receipts."""
import array
import gzip
import hashlib
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def verify(root):
    prior = root.parent / "qwen32b-capture-20261102"
    ref = root / "qwen32b-reference"
    auth = read(root / "AUTHORIZATION.json")
    limit = datetime.fromisoformat(auth["deadline_utc"]).timestamp()
    assert time.time() < limit
    manifest = read(root / "reference-evidence-sha.json")
    for name, proof in manifest.items():
        p = root / name
        data = p.read_bytes() if p.exists() else gzip.decompress(Path(str(p) + ".gz").read_bytes())
        assert (len(data), hashlib.sha256(data).hexdigest()) == (proof["length"], proof["sha256"])
    contract = read(prior / "input-contract.json")
    model = read(prior / "resume1-reference-failure-evidence/verification.json")
    assert model["sent_tensors_checked"] == 771 and model["sha256"] == auth["server_gguf_sha256"]
    live = read(root / "verified-live-1239.json")
    launch = read(ref / "launch.json")
    assert launch["identity"]["command"] == " ".join(launch["argv"]) + " "
    for receipt, process in zip((read(root / "controller-identity.json"), launch), live["processes"], strict=True):
        assert all(receipt["identity"][k] == process[k] for k in ("pid", "command", "start_ticks", "sid", "pgid"))
        assert process["affinity"] == [2] and process["AS"] == [128 << 30] * 2
    completed = read(ref / "process-result.json")
    assert completed["returncode"] == 0 and completed["status"] == "exited_zero"
    assert completed["started"] == launch["started"] and completed["ended"] < limit
    duration = completed["ended"] - completed["started"]
    assert 0 < duration <= auth["reference_seconds_max"]
    w = read(ref / "workload.json")
    expected = dict(passed=True, traced=False, eos_early=False, reference_gemm=False, mode="explicit_teacher_forcing",
                    prompt_tokens=55, warmup_decode_tokens=1, measured_decode_tokens=1, completed_decode_tokens=2,
                    context_capacity=256, threads=1, gpu_layers=0, vocab_size=152064, logits_rows=3, kv_cache_type="f32",
                    prompt_token_ids=contract["prompt_token_ids"], decode_input_token_ids=contract["teacher_token_ids"])
    assert all(w.get(k) == v for k, v in expected.items())
    route = read(ref / "routing.json")
    assert route["schema"] == "stage510-routing-v1" and route["overflow"] == 0 and route["single_application_thread"]
    records = route["records"]
    assert any(r["phase"] == "prefill" and r["route"] == "amx_bf16_gemm" for r in records)
    assert all(r["route"] != "cpu_fallback" or r["weight_type"] != "bf16" for r in records)
    for phase in ("warmup_decode", "measured_decode"):
        shapes = {(r["reduction"], r["outputs"]): r["calls"] for r in records
                  if r["phase"] == phase and r["route"] == "pim_bf16_gemv" and r["weight_type"] == "bf16"}
        assert shapes == {(5120, 5120):128, (5120, 1024):128, (5120, 27648):128, (27648, 5120):64, (5120, 152064):1}
    logits = array.array("f")
    logits.frombytes((ref / "logits.f32").read_bytes())
    if sys.byteorder != "little":
        logits.byteswap()
    width = w["vocab_size"]
    assert len(logits) == width * 3 and all(math.isfinite(v) for v in logits)
    assert [max(range(width), key=row.__getitem__) for row in (logits[i:i+width] for i in range(0,len(logits),width))] == w["greedy_prediction_token_ids"]
    snapshots = [json.loads(line) for line in gzip.decompress((root / "model-stage-resources.jsonl.gz").read_bytes()).splitlines()]
    reference_rows = [r for r in snapshots if r["phase"] == "qwen32b-reference"]
    assert reference_rows and reference_rows[0]["time"] <= completed["started"]+4 and reference_rows[-1]["time"] >= completed["ended"]-4
    assert all(0 < b["time"]-a["time"] < 5 for a,b in zip(reference_rows,reference_rows[1:]))
    peak = 0
    for r in [*snapshots, completed["resource"]]:
        assert r["swap_current"] == 0 and r["mem"]["MemAvailable"] >= 32 << 30
        assert all(p["VmSwap"] == 0 and p["affinity"] == [2] for p in r["processes"])
        assert r["limits"] == {"memory.high":str(6 << 30), "memory.max":str(7 << 30), "memory.swap.max":"0"}
        events = dict(row.split() for row in r["events"].splitlines())
        assert events["oom"] == events["oom_kill"] == "0"
        peak = max(peak, (32 << 20) + sum(p["VmRSS"] for p in r["processes"]))
        assert peak < 8 << 30
    diagnostics = [json.loads(line) for line in gzip.decompress((root/"reference-memory.jsonl.gz").read_bytes()).splitlines()]
    valid = [d for d in diagnostics if "probe_error" not in d]
    assert valid and all(d["start_ticks"] == launch["identity"]["start_ticks"] and d["status_bytes"]["VmSwap"] == 0 for d in valid)
    assert read(prior/"small-compatibility-preservation.json")["status"] == "passed" and read(prior/"small-independent-numeric.json")["passed"] is False
    return dict(status="accepted_cpu_reference", seconds=duration, at=time.time(), model_sha256=model["sha256"],
                reference_sha256={n:manifest["qwen32b-reference/"+n]["sha256"] for n in ("workload.json","routing.json","logits.f32")},
                rows=3, vocab_size=width, finite_logits=len(logits), greedy_tokens=w["greedy_prediction_token_ids"],
                gemv_per_decode=449, resource_snapshots=len(reference_rows), memory_samples=len(valid),
                probe_errors=[d for d in diagnostics if "probe_error" in d],
                observed_peak_rss_plus_reserve=peak, max_model_mapping_rss=max(d["model_rss_bytes"] for d in valid),
                min_memavailable=min(r["mem"]["MemAvailable"] for r in reference_rows))


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "reports/qwen32b-rss-20261103"
    result = verify(root)
    with (root / "reference-acceptance.json").open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result))
