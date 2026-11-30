"""Check and measure cross-instruction PIM translation prefetch on a closed ROI."""

import argparse
import hashlib
import shutil

import run_experiment as common


ROOT = common.ROOT
CAP = 4 * common.GIB
PROFILES = {
    "baseline": None,
    "next_dynamic": (1, False),
    "next_loop_pc": (1, True),
    "lead4": (4, False),
    "lead16": (16, False),
    "ideal_pb": None,
}


def setup():
    profiles = ROOT / "profiles"
    profiles.mkdir(exist_ok=False)
    pipeline = ROOT / "configs/champsim_pipeline_4level_itlb_4compute.json"
    mmu = ROOT / "configs/champsim_mmu_4level_shared_ptw_8_16.cfg"
    hashes = {key: hashlib.sha256(path.read_text().encode()).hexdigest()
              for key, path in (("pipeline", pipeline), ("mmu", mmu))}
    assert hashes == common.PINS, hashes
    (profiles / "shared.cfg").write_text(mmu.read_text())
    for name, mode in PROFILES.items():
        profile = common.read(pipeline)
        config = profile["translation_prefetch"]
        if mode:
            distance, loop_only = mode
            config.update(policy="perfect_pim_sequence", scope="pim", exact_timing="cross",
                          distance=8, cross_distance=distance, cross_loop_only=loop_only, cross_disjoint=True,
                          suppress_known_pim_pages=False)
        if name == "ideal_pb":
            config.update(policy="ideal_pim_pb", scope="pim")
        common.save(profiles / f"{name}.json", profile)
    common.save(profiles / "manifest.json", {
        "original": hashes, "binary": common.sha(common.BINARY),
        "profile": {name: common.sha(profiles / f"{name}.json") for name in PROFILES},
    })


def validate(summary, profile, warm, retired, pim):
    key = "baseline" if profile == "ideal_pb" else profile
    result = common.validation(summary, key, warm, retired, pim)
    m = summary["measurement"]
    if profile == "ideal_pb":
        ideal = m["prefetch"]["ideal_pim_pb"]
        assert ideal["fills"] > 0
        result["ideal_pb"] = ideal
    if PROFILES[profile]:
        distance, loop_only = PROFILES[profile]
        row = result["oracle"]
        assert (row["dynamic_pim_distance"], row["same_loop_next_pc"]) == (distance, loop_only)
        assert row["trigger"] == "after_last_demand_translation_submit"
        assert row["target_selection"] == "distinct_disjoint_matrix_pages"
        assert 0 < row["anchor_count"] <= row["demand_groups_triggered"] <= pim
    return result


def measure(profile, source, folder, warm, retired, pim, hints, hint_dir, target_set, cpu=None):
    env = {}
    if PROFILES[profile]:
        path = hint_dir / hints["file"]
        assert common.sha(path) == hints["sha256"]
        env["PIM_CROSS_HINTS"] = str(path)
        targets = ROOT / "targets" / target_set
        manifest = common.read(targets / "manifest.json")
        entry = manifest["profiles"][profile]
        target_path = targets / entry["file"]
        assert manifest["source_sha256"] == hints["sha256"]
        assert common.sha(target_path) == entry["sha256"]
        env["PIM_DISJOINT_HINTS"] = str(target_path)
    common.run(profile, source, folder, warm, retired, pim, cpu,
               validate_result=validate, cap=CAP, extra_env=env)


def gate():
    if not common.BINARY.exists():
        shutil.copy2(ROOT / "build/pim_ooo", common.BINARY)
    if not (ROOT / "profiles/manifest.json").exists():
        setup()
    hint_dir = ROOT / "inputs"
    manifest = common.read(hint_dir / "manifest.json")
    inp = manifest["gate"]
    source = ROOT / "inputs/gate.jsonl.gz"
    assert common.sha(source) == inp["source_sha256"]
    for name in PROFILES:
        measure(name, source, ROOT / "gates" / name, inp["warmup"],
                inp["measured"], inp["measured_pim"], inp, hint_dir, "gate")
    results = {name: common.read(ROOT / "gates" / name / "result.json") for name in PROFILES}
    assert any(row["prefetch_owner"]["completed_walks"] > 0 for row in results.values())
    assert any(row["prefetch_owner"]["pte_transactions"]["l1d"] > 0 for row in results.values())
    overlap_dir = ROOT / "overlap-input"
    overlap = common.read(overlap_dir / "manifest.json")
    overlap_result = ROOT / "gates-overlap" / "next_dynamic"
    measure("next_dynamic", overlap_dir / "gate.jsonl.gz", overlap_result, overlap["warmup"],
            overlap["measured"], overlap["measured_pim"], overlap, overlap_dir, "overlap")
    overlap_oracle = common.read(overlap_result / "result.json")["oracle"]
    assert overlap_oracle["current_instruction_page_skips"] == 0
    assert overlap_oracle["repeated_target_page_skips"] > 0
    common.save(ROOT / "gate-pass.json", {"pass": list(PROFILES), "binary": common.sha(common.BINARY),
                                        "overlap_input": overlap, "overlap": overlap_oracle})


def full(profile, cpu):
    receipt = common.read(ROOT / "gate-pass.json")
    assert common.sha(common.BINARY) == receipt["binary"] and profile in receipt["pass"]
    previous = ROOT.parent / "perfect-pim-prefetch-20261130-v1" / "input-r2"
    inp = common.read(previous / "input.json")
    hints = common.read(ROOT / "inputs/manifest.json")["full"]
    source = previous / inp["file"]
    assert common.sha(source) == inp["sha256"] == hints["source_sha256"]
    measure(profile, source, ROOT / "formal" / profile, inp["warmup"], inp["measured"],
            inp["counts"]["measured_pim"], hints, ROOT / "inputs", "full", cpu)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("gate")
    formal = commands.add_parser("full")
    formal.add_argument("--profile", choices=PROFILES, required=True)
    formal.add_argument("--cpu", type=int, required=True)
    args = parser.parse_args()
    if args.command == "gate":
        gate()
    else:
        full(args.profile, args.cpu)


if __name__ == "__main__":
    main()
