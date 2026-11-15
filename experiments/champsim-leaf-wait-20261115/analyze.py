"""Read a drained ChampSim ROI and quantify occupied walker slot-cycles."""
import argparse
import hashlib
import json
from pathlib import Path


def analyze(path):
    raw = path.read_bytes()
    s = json.loads(raw)['summary']
    roi = s['measurement']
    q = roi['mmu']
    assert s['status'] == 'passed' and 'drained' in roi['policy']
    assert not roi['neighborhood']['enabled'] and roi['prefetch']['issued'] == 0
    assert s['mmu_final_occupancy'] == [0]*5
    stages = roi['rootcause']['operation_stage_cycles'].values()
    pending = sum(a['pte_pending'] for a in stages)
    walkers = s['mmu_resources']['walkers']
    held = q['walker_occupancy_sum']
    out = dict(output_sha256=hashlib.sha256(raw).hexdigest(), cycles=roi['cycles'], retired=roi['retired'],
               walks=q['walks'], walker_slot_cycles=held, available_walker_slot_cycles=walkers*roi['cycles'],
               all_pte_pending_cycles=pending, full_walker_cycles=q['walker_saturated_cycles'],
               walker_queue=q['ptw_queue_wait_cycles'], stlb_mshr_full_cycles=q['stlb_mshr_full_cycles'],
               dtlb_mshr_full_cycles=q['l1_mshr_full_cycles'])
    if 'leaf_wait' in q:
        data = q['leaf_wait']; sources = data['by_return_source']
        count = lambda field: sum(x[field] for x in sources.values())
        leaf = count('leaf_held_cycles'); detached = count('leaf_detached_cycles')
        assert pending == leaf + detached + count('upper_pending_cycles') and 0 <= leaf <= held
        assert data['release_count'] == data['release_completed'] and data['held_slot_cycles'] == held
        assert data['full_with_queue_and_held_leaf_cycles'] <= data['full_with_queue_cycles'] <= q['walker_saturated_cycles']
        assert data['eligible_leaf_held_cycles'] <= leaf
        out.update(leaf_held_cycles=leaf, leaf_detached_cycles=detached, exact=True,
                   leaf_percent_of_occupied=100*leaf/held if held else None,
                   leaf_percent_of_total_capacity=100*leaf/(walkers*roi['cycles']),
                   dram_return_leaf_percent_of_occupied=100*sources['dram']['leaf_held_cycles']/held if held else None,
                   detail=data)
    else:
        # In the existing 4-KiB demand-only, non-Oracle baseline every walk completes one terminal read.
        # A follower joining a line after physical issue cannot wait longer than that line's complete MMU lifetime.
        levels = s['physical_layout']['page_table_levels']
        psc = q['psc']['all']
        assert q['prefetch_walks'] == 0 and q['demand_walks'] == q['walks'] == psc['queries']
        assert q['pte_references'] == levels*q['walks'] - psc['skipped_levels']
        assert held == q['walk_service_cycles']['sum'] == sum(a[k] for a in stages for k in ('psc_lookup','pte_issue_wait','pte_pending','fill_wait'))
        upper = q['pte_references'] - q['walks']; max_memory = s['mmu']['memory_latency_max']
        lower = max(0, pending-upper*max_memory)
        out.update(exact=False, nonleaf_logical_reads=upper, maximum_full_run_line_latency=max_memory,
                   leaf_slot_cycle_bounds=[lower,pending],
                   leaf_percent_of_occupied_bounds=[100*x/held for x in (lower,pending)],
                   leaf_percent_of_total_capacity_bounds=[100*x/(walkers*roi['cycles']) for x in (lower,pending)])
    return out


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output', type=Path)
    args=p.parse_args()
    print(json.dumps(analyze(args.output), indent=2))
