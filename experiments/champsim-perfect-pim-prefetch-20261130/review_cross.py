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
    prior_root = ROOT.parent / "cross-pim-prefetch-after-demand-20261130-v1"
    prior_cross = read(prior_root / "paired-review.json")
    assert prior_cross["input"] == inp
    assert prior_cross["hints"] == read(ROOT / "inputs/manifest.json")
    targets = read(ROOT / "targets/full/manifest.json")
    assert targets["source_sha256"] == prior_cross["hints"]["full"]["sha256"]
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
        compare = read(prior_root / "profiles" / f"{name}.json")
        if PROFILES[name]:
            compare["translation_prefetch"]["cross_disjoint"] = True
        assert other == compare
        assert {k: v for k, v in other.items() if k != "translation_prefetch"} == base_parameters
        assert launches["lanes"][name]["returncode"] == 0
        peak = stored["cgroup_memory_peak"]
        assert 0 < peak <= CAP
        events = dict(line.split() for line in stored["cgroup_memory_events"].splitlines())
        assert events["oom"] == events["oom_kill"] == "0"
        row = validate(read(path)["summary"], name, inp["warmup"], inp["measured"],
                       inp["counts"]["measured_pim"])
        assert all(stored[key] == value for key, value in row.items())
        if PROFILES[name]:
            assert row["oracle"]["demand_groups_triggered"] == targets["profiles"][name]["measured_anchors"]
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
        row["cycles_with_fixed_dynamic_offset"] = prior_cross["results"][name]["cycles"]
    save(ROOT / "paired-review.json", {
        "binary": sha(BINARY), "input": inp, "hints": read(ROOT / "inputs/manifest.json"),
        "profiles": manifest, "launches": launches, "verified_baseline": baseline["cycles"],
        "gate": gate, "targets": targets, "results": data,
    })


if __name__ == "__main__":
    main()
