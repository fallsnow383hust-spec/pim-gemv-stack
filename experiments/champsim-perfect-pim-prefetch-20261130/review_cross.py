"""Independently check all full-run results against a matched ChampSim baseline."""

from run_cross import CAP, PROFILES, ROOT, validate
from run_experiment import BINARY, read, save, sha


def main():
    previous = ROOT.parent / "perfect-pim-prefetch-20261130-v1"
    inp = read(previous / "input-r2/input.json")
    manifest = read(ROOT / "profiles/manifest.json")
    launches = read(ROOT / "formal-launch.json")
    gate = read(ROOT / "gate-pass.json")
    assert sha(BINARY) == manifest["binary"] == launches["binary"] == gate["binary"]
    historical = read(previous / "formal/baseline/result.json")
    prior_cross = read(ROOT.parent / "cross-pim-prefetch-20261130-v1/paired-review.json")
    assert prior_cross["input"] == inp and prior_cross["profiles"]["profile"] == manifest["profile"]
    assert prior_cross["hints"] == read(ROOT / "inputs/manifest.json")
    assert launches["cap_per_lane"] == CAP
    data = {}
    base_parameters = read(ROOT / "profiles/baseline.json")
    base_parameters.pop("translation_prefetch")
    for name in PROFILES:
        folder = ROOT / "formal" / name
        stored = read(folder / "result.json")
        path = folder / "output.json"
        config = ROOT / "profiles" / f"{name}.json"
        assert sha(path) == stored["output_sha256"]
        assert sha(config) == manifest["profile"][name]
        other = read(config)
        other.pop("translation_prefetch")
        assert other == base_parameters
        assert launches["lanes"][name]["returncode"] == 0
        peak = stored["cgroup_memory_peak"]
        assert 0 < peak <= CAP
        events = dict(line.split() for line in stored["cgroup_memory_events"].splitlines())
        assert events["oom"] == events["oom_kill"] == "0"
        row = validate(read(path)["summary"], name, inp["warmup"], inp["measured"],
                       inp["counts"]["measured_pim"])
        assert all(stored[key] == value for key, value in row.items())
        assert row["layout"] == historical["layout"] and row["backend"] == historical["backend"]
        data[name] = stored
    baseline = data["baseline"]
    assert baseline["cycles"] == historical["cycles"]
    assert baseline["mmu"] == historical["mmu"]
    assert baseline["matrix_translation"] == historical["matrix_translation"]
    assert data["ideal_pb"]["cycles"] == prior_cross["results"]["ideal_pb"]["cycles"]
    for name, row in data.items():
        row["cycles_saved"] = baseline["cycles"] - row["cycles"]
        row["cycle_reduction_pct"] = 100 * row["cycles_saved"] / baseline["cycles"]
        row["speedup"] = baseline["cycles"] / row["cycles"]
        row["cycles_with_dispatch_trigger"] = prior_cross["results"][name]["cycles"]
    save(ROOT / "paired-review.json", {
        "binary": sha(BINARY), "input": inp, "hints": read(ROOT / "inputs/manifest.json"),
        "profiles": manifest, "launches": launches, "verified_baseline": baseline["cycles"],
        "gate": gate, "results": data,
    })


if __name__ == "__main__":
    main()
