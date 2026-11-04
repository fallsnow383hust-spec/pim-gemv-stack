"""Export a completed timing result without launching or changing a replay.

Keep the complete small summary, flatten it without dropping unknown counters,
and distinguish measured data, missing observers and paired interventions.
This exporter is not the simulator/input acceptance gate.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


HERE = Path(__file__).resolve().parent
MAX_JSON_BYTES = 8 * 1024**2
OWNERS = ("cpu", "pim_matrix", "pim_vector", "pim_other", "prefetch")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_small(path):
    require(path.is_file() and path.stat().st_size <= MAX_JSON_BYTES,
            f"not a small result JSON: {path}")
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def leaf_rows(value, parts=()):
    """JSON pointer paths preserve every scalar, null, and empty container."""
    if isinstance(value, dict) and value:
        for key, child in sorted(value.items()):
            yield from leaf_rows(child, (*parts, key.replace("~", "~0").replace("/", "~1")))
    elif isinstance(value, list) and value:
        for i, child in enumerate(value):
            yield from leaf_rows(child, (*parts, str(i)))
    else:
        yield "/" + "/".join(parts), value


def lookup(value, parts):
    for part in parts:
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def validate_counts(summary):
    require(summary.get("status") == "passed", "simulator did not report success")
    require(isinstance(summary.get("measurement"), dict), "timed measurement missing")
    m = summary["measurement"]
    require(m["cycles"] > 0, "non-positive measured cycles")
    require(m["instructions"] == m["retired"] == m["cpu_instructions"] + m["pim_instructions"],
            "retirement conservation failed")
    require(sum(m["cycle_partition"].values()) == m["cycles"], "cycle partition failed")
    for prefix in ("translation", "data"):
        require(m[prefix + "_requests"] == m[prefix + "_responses"], f"{prefix} not drained")
    accounting = m["translation_accounting"]
    require(accounting["retired_architectural_instructions"] == m["retired"], "MPKI denominator mismatch")
    owners = accounting["by_owner"]
    require(set(OWNERS) <= set(owners), "translation owner categories missing")
    for key, owner in owners.items():
        require(owner["requests"] == owner["completed"], f"{key}: unbalanced owner requests")
        for level in ("l1", "stlb"):
            t = owner[level]
            require(t["tag_hits"] + t["tag_misses"] == t["tag_lookups"], f"{key}/{level}: tag count")
            require(t["effective_hits"] + t["effective_misses"] == t["probes"], f"{key}/{level}: effective count")
    for path, value in leaf_rows(summary):
        if isinstance(value, float):
            require(math.isfinite(value), f"non-finite result at {path}")


def derived_rates(m):
    rows = []

    def rate(name, numerator, denominator, unit, scale=1):
        rows.append(dict(metric=name, numerator=numerator, denominator=denominator,
                         value=scale * numerator / denominator if denominator else None,
                         scale=scale, unit=unit,
                         missing_reason=None if denominator else "zero denominator"))

    rate("ipc_architectural", m["retired"], m["cycles"], "instructions/cycle")
    rate("translation_cycle_partition_fraction", m["cycle_partition"]["translation"],
         m["cycles"], "fraction of measured cycles; not counterfactual slowdown")
    owners = m["translation_accounting"]["by_owner"]
    for name, owner in owners.items():
        for level in ("l1", "stlb"):
            t = owner[level]
            for kind in ("tag", "effective"):
                count = t[kind + "_misses"]
                base = t["tag_lookups" if kind == "tag" else "probes"]
                rate(f"{name}.{level}.{kind}_miss_fraction", count, base, "misses/probes")
                rate(f"{name}.{level}.{kind}_mpki_architectural", count, m["retired"],
                     "misses/1000 same-window retired CPU+PIM instructions", 1000)
        rate(f"{name}.mean_independent_walk_cycles", owner["walk_cycles"], owner["completed_walks"],
             "cycles/independent completed walk")
    pim = [owners[key] for key in ("pim_matrix", "pim_vector", "pim_other")]
    for level in ("l1", "stlb"):
        for kind in ("tag", "effective"):
            count = sum(o[level][kind + "_misses"] for o in pim)
            rate(f"pim_all.{level}.{kind}_mpki_architectural", count, m["retired"],
                 "misses/1000 same-window retired CPU+PIM instructions", 1000)
            rate(f"pim_all.{level}.{kind}_misses_per_1000_pim", count, m["pim_instructions"],
                 "misses/1000 same-window PIM tile instructions", 1000)
    rate("pim_all.mean_independent_walk_cycles", sum(o["walk_cycles"] for o in pim),
         sum(o["completed_walks"] for o in pim), "cycles/independent completed walk")
    return rows


def collect(output, contract):
    s = output["summary"]
    validate_counts(s)
    coverage = []
    for family in contract["families"]:
        paths = family.get("summary_paths", [])
        missing = ["/" + "/".join(p) for p in paths if not lookup(s, p)[0]]
        state = ("present_in_result" if paths and not missing else
                 "missing_result_fields" if paths else family["availability"])
        coverage.append(dict(id=family["id"], state=state, missing_paths=missing,
                             note=family["note"]))
    return dict(schema="gemv-pim-metrics-export-v1", status="exported_existing_timing_result",
                simulation_executed=False, coverage_is_not_run_acceptance=True,
                contract_schema=contract["schema"], coverage=coverage,
                derived=derived_rates(s["measurement"]), raw_summary=s,
                scope_rules=contract["scope_rules"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="completed simulator output.json; never a trace")
    parser.add_argument("destination", type=Path, help="new export directory")
    args = parser.parse_args()
    raw, source_sha = load_small(args.result)
    contract, contract_sha = load_small(HERE / "contract.json")
    result = collect(raw, contract)
    result["source"] = dict(path=str(args.result.resolve()), sha256=source_sha,
                            contract_sha256=contract_sha)
    args.destination.mkdir(parents=True, exist_ok=False)
    with (args.destination / "metrics.json").open("w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    with (args.destination / "all-counters.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("scope", "json_pointer", "json_value"))
        for path, value in leaf_rows(result["raw_summary"]):
            scope = ("measurement" if path.startswith("/measurement/") or
                     path.startswith("/bounded_backend/measurement_counters/") else "whole_run_or_metadata")
            writer.writerow((scope, path, json.dumps(value, ensure_ascii=False, allow_nan=False)))
    print(json.dumps(dict(status=result["status"], destination=str(args.destination),
                         source_sha256=source_sha, families=len(result["coverage"]))))


if __name__ == "__main__":
    main()
