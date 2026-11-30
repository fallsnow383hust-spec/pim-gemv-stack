"""Rank future PIM instructions by their exact 4 KiB matrix page sets."""

from array import array
from collections import Counter, OrderedDict, defaultdict
import json
from pathlib import Path

from prepare_cross import prepare_overlap_gate
from prepare_input import sha


PROFILES = ("next_dynamic", "lead4", "lead16", "next_loop_pc")
DISTANCES = (1, 4, 16)


def matrix_pages(row):
    _, _, _, base, _, stride, _, cols = row
    pages = set()
    for va in range(base, base + cols * stride, stride):
        pages.add(va >> 12)
        pages.add((va + 63) >> 12)
    return frozenset(pages)


def same_loop_step(previous, following):
    _, _, asid, matrix, vector, stride, rows, _ = previous
    _, _, next_asid, next_matrix, next_vector, next_stride, next_rows, _ = following
    return (next_asid == asid and next_vector == vector and next_stride == stride
            and next_rows == rows and next_matrix - matrix == 32 * stride)


def choose(rows, pages, warm):
    pims = len(rows)
    choices = {name: array("I", [pims]) * pims for name in PROFILES}
    upcoming = defaultdict(OrderedDict)
    phase = False
    for i in range(pims - 1, -1, -1):
        current = rows[i]
        in_warmup = current[0] <= warm
        if in_warmup != phase:
            upcoming.clear()
            phase = in_warmup
        seen = upcoming[current[2]]
        rank = 0
        footprint = pages[i]
        for other, future in seen.items():
            if footprint.isdisjoint(other):
                rank += 1
                if rank in DISTANCES:
                    choices[PROFILES[DISTANCES.index(rank)]][i] = future
                if rank == DISTANCES[-1]:
                    break
        seen[footprint] = i
        seen.move_to_end(footprint, last=False)
        for j in range(i + 1, pims):
            candidate = rows[j]
            if (candidate[0] <= warm) != in_warmup or not same_loop_step(rows[j - 1], candidate):
                break
            if candidate[1] != current[1] and footprint.isdisjoint(pages[j]):
                choices["next_loop_pc"][i] = j
                break
    return choices


def summarize_overlap(rows, pages, warm):
    histogram = {}
    for d in DISTANCES:
        counts, partial = Counter(), Counter()
        for i in range(d, len(rows)):
            if rows[i - d][0] <= warm or rows[i - d][2] != rows[i][2]:
                continue
            a, b = pages[i - d], pages[i]
            if a == b:
                counts["identical"] += 1
            elif a.isdisjoint(b):
                counts["disjoint"] += 1
            else:
                counts["partial"] += 1
                partial[len(a & b)] += 1
        histogram[d] = dict(counts, partial_shared_pages=dict(partial))
    return histogram


def prepare(source, info, output, warm, audit=False):
    assert sha(source) == info["sha256"]
    output.mkdir(parents=True, exist_ok=False)
    with source.open() as stream:
        rows = [tuple(map(int, line.split())) for line in stream]
    assert len(rows) == info["pim_count"]
    interned = {}
    pages = []
    for row in rows:
        footprint = matrix_pages(row)
        pages.append(interned.setdefault(footprint, footprint))
    choices = choose(rows, pages, warm)
    if output.name == "overlap":
        # In the directed gate, adjacent footprints share page A. The first
        # fully disjoint target for the first instruction is the third PIM.
        assert not pages[0].isdisjoint(pages[1]) and pages[0].isdisjoint(pages[2])
        assert choices["next_dynamic"][0] == 2
    entries = {}
    for name, indexes in choices.items():
        path = output / f"{name}.targets"
        leads = Counter()
        with path.open("x", encoding="ascii") as stream:
            for i, j in enumerate(indexes):
                anchor = rows[i][0]
                if j == len(rows):
                    stream.write(f"{anchor} 0\n")
                    continue
                stream.write(f"{anchor} " + " ".join(map(str, rows[j])) + "\n")
                if anchor > warm:
                    leads[j - i] += 1
        count = leads.total()
        thresholds = [(count + 1) // 2, (95 * count + 99) // 100]
        quantiles = []
        running = 0
        for distance, frequency in sorted(leads.items()):
            running += frequency
            while thresholds and running >= thresholds[0]:
                quantiles.append(distance)
                thresholds.pop(0)
        entries[name] = dict(file=path.name, sha256=sha(path), measured_anchors=count,
                             raw_pim_distance_p50=quantiles[0] if quantiles else None,
                             raw_pim_distance_p95=quantiles[1] if quantiles else None,
                             raw_pim_distance_max=max(leads, default=None))
    manifest = {"selection": "distinct_disjoint_matrix_pages", "source_sha256": info["sha256"],
                "profiles": entries}
    if audit:
        manifest["fixed_offset_overlap"] = summarize_overlap(rows, pages, warm)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def main():
    inputs = Path("inputs")
    manifest = json.loads((inputs / "manifest.json").read_text())
    overlap_dir = Path("overlap-input")
    overlap = prepare_overlap_gate(overlap_dir)
    gate = manifest["gate"]
    prepare(inputs / gate["file"], gate, Path("targets/gate"), gate["warmup"])
    prepare(overlap_dir / overlap["file"], overlap, Path("targets/overlap"), overlap["warmup"])
    full = manifest["full"]
    prepare(inputs / full["file"], full, Path("targets/full"), 19_027_196, audit=True)


if __name__ == "__main__":
    main()
