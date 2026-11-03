"""Construct a common data placement and common page-table frames for both page sizes."""
import hashlib
import json
from collections import defaultdict

K = 4096
H = 512 * K


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def placement(vm, capacity=32 << 30):
    spans = defaultdict(list)
    for seg in vm['segments']:
        va, length = seg['va_base'], seg['length']
        assert seg['page_size'] == K and length > 0 and va % K == length % K == 0
        end = va + length
        while va < end:
            base = va // H * H
            stop = min(end, base + H)
            spans[base].append([(va-base)//K, (stop-va)//K])
            va = stop
    tables = {}
    regions = []
    huge = pages = 0
    for i, (va, pieces) in enumerate(sorted(spans.items()), 1):
        runs = []
        for first, count in sorted(pieces):
            if runs and sum(runs[-1]) == first:
                runs[-1][1] += count
            else:
                assert not runs or sum(runs[-1]) < first
                runs.append([first, count])
        frames = []
        for level in (4, 3, 2, 1):
            key = (level, va >> (12 + 9*level))
            if key not in tables:
                tables[key] = capacity - (len(tables)+1)*K
            frames.append(tables[key])
        regions.append([va, i*H, frames, runs])
        pages += sum(n for _, n in runs)
        huge += runs == [[0, 512]]
    assert regions and (len(regions)+1)*H <= min(tables.values())
    sha = digest(regions)
    return dict(regions=regions, data_and_table_sha256=sha, data_pages=pages,
                table_frames=len(tables), large_candidates=huge, dram_bytes=capacity,
                layout_ids={mode: digest([sha, mode, 'paired-v1']) for mode in ('4k','2m')})
