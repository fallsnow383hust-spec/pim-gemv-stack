"""Qualify the five-level mapped profile in its isolated server work directory."""
import json
import os
from pathlib import Path
import subprocess
import sys

from prepare import ROOT, HIST, check, monitored, read, save, sha


def main():
    build = ROOT/'build'
    sim = build/'pim_ooo'
    cfg = ROOT/'champsim_mmu_5level_itlb_official_reference.cfg'
    upstream = ROOT/'champsim_config.json'
    check(sha(upstream) == '34ecaffaf022890b850729c606bca1d909cc09d70d51a7dead92bfe8fb741217', 'upstream example')
    check(sha(cfg) == '36afb263d004b85dcf9b047c81995ba0cdc0c6636e84ac3adfbf9404bc7d24d9', 'mapped profile')
    receipt = read(ROOT/'build-receipt.json')
    check(receipt['page_table_levels'] == 5 and sha(sim) == receipt['sha256'], 'five-level binary')
    official = read(upstream)
    depth = official['virtual_memory']['num_levels']
    check(depth == 5 and official['page_size'] == official['virtual_memory']['pte_page_size'] == 4096, 'VM geometry')
    expected = {'depth': [depth, 1]}
    for name in ('ITLB', 'DTLB', 'STLB'):
        expected[name] = [official[name][k] for k in ('sets', 'ways', 'latency', 'mshr_size', 'max_tag_check')]
    ptw = official['PTW']
    for level in range(depth, 1, -1):
        expected[f'PSCL{level}'] = [ptw[f'pscl{level}_{k}'] for k in ('set', 'way')]
    expected['PTW'] = [ptw['rq_size'], ptw['max_read'], 4, 4, 1, 1]
    probe = ROOT/'profile_probe'
    monitored(['c++', '-std=c++17', '-DPIM_PAGE_TABLE_LEVELS=5', '-I', build/'source/mmu', ROOT/'profile_probe.cc',
               build/'mmu.o', build/'translation_prefetch.o', build/'neighborhood.o', '-o', probe], ROOT/'probe-build.log')
    parsed = {}
    for line in subprocess.check_output([probe, cfg], text=True).splitlines():
        key, *values = line.split()
        parsed[key] = list(map(int, values))
    check(parsed == expected, 'compiled MMU configuration differs from mapping')
    previous = ROOT.parent/'itlb32b-pair-20261115-v2'
    old_pipe = previous/'source/configs/champsim_pipeline_4level_itlb.json'
    check(sha(old_pipe) == read(previous/'build-result.json')['baseline_sha256'], 'original PIM pipeline')
    pipeline = read(old_pipe)
    pipeline['scope'] = '32B paired experiment with five-level mapped ChampSim MMU settings.'
    pipeline['description'] = 'Shared instruction and data translation, bounded PIM and timed cache/DRAM.'
    off, on = ROOT/'baseline.json', ROOT/'neighborhood.json'
    check(pipeline['neighborhood'] == dict(enabled=False, scan_latency=1, scan_width=1), 'baseline mechanism')
    save(off, pipeline)
    pipeline['neighborhood']['enabled'] = True
    save(on, pipeline)
    disabled = ROOT/'data-only-gate.cfg'
    disabled.write_text(cfg.read_text().replace('model_itlb 1', 'model_itlb 0'))
    monitored([sys.executable, '-B', ROOT/'frontend_gate.py', sim, off, disabled, cfg, '--page-table-levels', '5'],
              ROOT/'frontend-gate.log')
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    gates = []
    for name, mode in [('baseline', off), ('neighborhood', on)]:
        out = ROOT/(name+'-gate.json')
        monitored([sim, mode, cfg, HIST/'gate.jsonl.gz', out], ROOT/(name+'-gate.log'), env=env)
        summary = read(out)['summary']
        fetch, n = summary['instruction_translation'], summary['neighborhood']
        check(summary['status'] == 'passed' and summary['retired'] == 16384, 'small trace work')
        check(fetch['requests'] == fetch['completed'] > 0 and fetch['final_itlb_mshrs'] == 0, 'ITLB balance')
        check(summary['mmu_final_occupancy'] == [0]*5 and summary['mmu_resources']['page_table_levels'] == 5, 'five-level drain')
        check(n['enabled'] == (name == 'neighborhood') and (n['updates'] > 0) == n['enabled'] and n['faults'] == 0, 'mechanism')
        check(len(n['updates_by_level']) == 5, 'per-level counters')
        gates.append(dict(case=name, retired=summary['retired'], fetches=fetch['requests'], updates=n['updates'],
                          layout=summary['physical_layout']['layout_sha256']))
    check(gates[0]['layout'] == gates[1]['layout'], 'small-trace layout mismatch')
    save(ROOT/'build-result.json', dict(accepted=True, upstream_commit='cc508a563345eeceece3b3f8a36449ece3b83878',
         upstream_config_sha256=sha(upstream), source_commit=receipt['frozen_source_commit'], binary_sha256=sha(sim),
         cfg_sha256=sha(cfg), baseline_sha256=sha(off), neighborhood_sha256=sha(on), parsed=parsed, gates=gates))


if __name__ == '__main__':
    main()
