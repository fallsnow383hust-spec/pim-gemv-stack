"""Run the fixed seven Qwen32B windows for each of two warm-up histories."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shlex
import sys
import time
import traceback

from ram_workspace import (WORK, SERVER, GIB, HostMemoryReserveReached, available_memory, check,
                           enter, monitored, read, save, timestamp)

BUILD = Path('/dev/shm/pim-four-compute-full64-20261116-side-01a1e3e8')
BIN = BUILD / 'build/pim_ooo'
PIPE = BUILD / 'configs/champsim_pipeline_4level_itlb_4compute.json'
MMU = BUILD / 'configs/champsim_mmu_4level_itlb_8_16.cfg'
CACHE = Path('/dev/shm/pim-neighborhood-speedup-20261111/layer001-warm1.jsonl.gz')
ORIGINAL = SERVER / 'qwen32b-replay-20261104-v1'
INVENTORY = SERVER / 'qwen32b-timing-input-v4/qwen32b-first-v1/inventory.json'
UNIT = 'pim-four-compute-strata-20261116-v1'
UNITS = ['layer-001', 'layer-011', 'layer-032', 'layer-053', 'layer-064', 'entry', 'head_tail']
HASHES = {
    BIN: 'a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85',
    PIPE: 'a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3',
    MMU: 'e735ed60986786bd5f84ac43433960ed7fd2dcda777df72f96891ce604f164a0',
    INVENTORY: '8356686574f22641ec5b004ce7bb7b0817800f508a04a696becc9e320031ca83',
    ORIGINAL/'jobs.json': 'd4a4b3c9d88553d41797bc2129d9c4005e39580e11d39d259cb6630eb9edb35a',
    ORIGINAL/'settings.json': 'bd0a252848eb9d8086088c267ee2083d1de4f623537bdc6774657d796b9a2482',
}
FIRST = 'layer-001-warm1'
HOST_RESERVE_BYTES = 16 * GIB
ADMISSION_BYTES = HOST_RESERVE_BYTES + 17 * GIB


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def code_pages():
    return [[1, page * 4096] for begin, end in read(INVENTORY)['code_page_ranges']
            for page in range(begin, end)]


def reference_jobs():
    return {j['name']: j for j in read(ORIGINAL/'jobs.json')}


def inspect_case(directory, job, prior_layout, *, l1_mshrs=8, stlb_mshrs=16, inventory_counts=None,
                 pending_queue=4, walkers=4):
    summary = read(directory/'output.json')['summary']
    check(json.loads((directory/'sim.log').read_text().splitlines()[-1]) == summary, 'stdout / output mismatch')
    m = summary['measurement']
    warm, begin, end = (job[k] for k in ('warmup_begin', 'begin', 'end'))
    check(summary['status'] == 'passed' and summary['retired'] == summary['instructions'] == end-warm, 'full window')
    check(m['warmup_instructions'] == begin-warm and m['instructions'] == m['retired'] == end-begin, 'ROI')
    check(m['pim_instructions'] == m['pim_isa']['completed'] == job['expected_pim'], 'PIM work')
    check(summary['mmu_resources'] == dict(l1_mshrs=l1_mshrs, stlb_mshrs=stlb_mshrs, pending_queue=pending_queue, walkers=walkers,
                                          page_table_levels=4), 'MMU configuration')
    check(summary['instruction_translation']['itlb_mshrs'] == 4 and summary['mmu_final_occupancy'] == [0]*5
          and summary['instruction_translation']['final_itlb_mshrs'] == 0, 'drain / ITLB')
    layout = summary['physical_layout']
    if inventory_counts is None:
        inventory_counts = (15652692, len(code_pages()))
    check((layout['data_pages'], layout['instruction_pages']) == inventory_counts, 'global inventory')
    if prior_layout:
        check(layout['layout_sha256'] == prior_layout, 'physical mapping changed between samples')
    for window in (summary, m):
        f = window['instruction_translation']
        check(f['requests'] == f['completed'] == f['hits']+f['misses'] and f['requests'] > 0, 'ITLB traffic')
        check(window['translation_requests'] == window['translation_responses']
              and window['data_requests'] == window['data_responses'], 'data/translation conservation')
        check(not window['neighborhood']['enabled'] and window['prefetch']['issued'] == 0, 'baseline')
    h = summary['memory_hierarchy']
    check(h['pte_issued'] == h['pte_completed'] and h['pte_issued'] > 0
          and h['data_issued'] + h['data_merges'] == h['data_completed'] == summary['data_responses'], 'memory balance')
    back = summary['bounded_backend']
    check(back['config']['groups'] == 4 and back['config']['return_lanes'] == 2, 'compute profile')
    hist = back['measurement_counters']['cycles_by_computing']
    check(set(hist) <= set('01234') and sum(hist.values()) > 0 and m['cycles'] > 0, 'compute histogram')
    return dict(measured_cycles=m['cycles'], measured_instructions=m['retired'], measured_pim=m['pim_instructions'],
                warmup_instructions=m['warmup_instructions'], computing_cycles=hist, computing_sample_cycles=sum(hist.values()),
                layout_sha256=layout['layout_sha256'], inventory_sha256=layout['inventory_sha256'],
                walks=m['mmu']['walks'], pte_lines=m['mmu']['memory_transactions'], ifetch=m['instruction_translation'],
                peak_computing=back['whole_run_peaks']['computing'], output_sha256=sha(directory/'output.json'))


def run():
    cg = enter(UNIT)
    for path, digest in HASHES.items():
        check(sha(path) == digest, 'version mismatch: '+str(path))
    pages = code_pages()
    check(len(pages) == len({v for _, v in pages}) == 166, 'whole-capture instruction pages')
    meta = CACHE.stat()
    check([meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns] ==
          [27, 107287, 595440594, 1794382031339209629], 'cached first window changed')
    jobs = reference_jobs()
    contract = read(WORK/'strata-contract.json')
    order = [f'{unit}-warm{depth}' for depth in (1, 4) for unit in UNITS]
    check(set(order) == set(jobs) == set(contract['inputs']), 'window scope')
    receipt = WORK/'campaign.json'
    data = read(receipt) if receipt.exists() else dict(start=timestamp(), order=order, accepted={}, status='starting',
        source_commit='5ed34257cbeda4c08596b879fcecbef221284a14', hashes={str(k):v for k,v in HASHES.items()},
        global_code_pages=len(pages), memory_max=(cg/'memory.max').read_text().strip(),
        swap_max=(cg/'memory.swap.max').read_text().strip())
    data['host_memory_policy'] = dict(reserve_bytes=HOST_RESERVE_BYTES, admission_bytes=ADMISSION_BYTES)
    save(receipt, data)
    layout = next((v['metrics']['layout_sha256'] for v in data['accepted'].values()), None)
    for name, case in data['accepted'].items():
        check(name in order and sha(WORK/name/'output.json') == case['metrics']['output_sha256'], 'accepted output changed')
    pending = [name for name in order if name not in data['accepted']]
    retry_at = {}
    while pending:
        now = time.monotonic()
        name = next((key for key in pending if retry_at.get(key, 0) <= now), None)
        if name is None:
            save(WORK/'state.json',dict(status='waiting_memory_after_interruption',cases=pending,time=timestamp()))
            time.sleep(min(5, min(retry_at[key] for key in pending)-now))
            continue
        job = jobs[name]
        if name != FIRST:
            while not (WORK/'input-ready.json').is_file():
                save(WORK/'state.json',dict(status='waiting_for_source',case=name,time=timestamp()))
                time.sleep(5)
            check(read(WORK/'input-ready.json')['sha256'] == contract['raw']['sha256'], 'raw source receipt')
        while (available := available_memory()) < ADMISSION_BYTES:
            save(WORK/'state.json',dict(status='waiting_memory',case=name,time=timestamp(),
                                        available=available, required=ADMISSION_BYTES))
            time.sleep(5)
        directory = WORK/name
        directory.mkdir()
        data.update(status='running',current=name)
        save(receipt, data)
        env = dict(os.environ, PIM_HOST_INSTRUCTION_LIMIT=str(job['end']-job['warmup_begin']),
                   PIM_HOST_ASYNC_TRACE='0', PIM_HOST_TYPED_TRACE='0')
        feed = [sys.executable, '-B', str(WORK/'strata_feed.py'), name]
        sim = [str(BIN), str(PIPE), str(MMU), '-', str(directory/'output.json')]
        pipe = shlex.join(feed)+' | '+shlex.join(sim)
        try:
            runtime = monitored(['bash','-o','pipefail','-c',pipe],directory/'sim.log',cg,env=env,
                                state=WORK/'state.json',label=name,timeout=6*3600,reserve_bytes=HOST_RESERVE_BYTES)
        except HostMemoryReserveReached as exc:
            # monitored() has reaped this process group. Keep the evidence before reusing the window name.
            history = data.setdefault('reserve_interruptions', [])
            archive = WORK/'attempts'/f'{name}-{time.time_ns()}'
            archive.parent.mkdir(exist_ok=True)
            directory.rename(archive)
            interruption = dict(case=name, time=timestamp(), start_available=exc.start_available,
                                available=exc.available, reserve_bytes=exc.reserve_bytes, archive=str(archive.relative_to(WORK)))
            save(archive/'interruption.json', interruption)
            history.append(interruption)
            pending.remove(name)
            pending.append(name)
            attempts = sum(row['case'] == name for row in history)
            retry_at[name] = time.monotonic() + min(60 * attempts, 900)
            data.update(status='waiting_memory_after_interruption', current=None)
            save(receipt, data)
            save(WORK/'state.json', dict(status=data['status'], **interruption))
            continue
        source = read(directory/'input.json')
        check(source['normalized_original_sha256'] == contract['inputs'][name]['sha256'], 'input receipt mismatch')
        metrics = inspect_case(directory,job,layout)
        layout = metrics['layout_sha256']
        data['accepted'][name] = dict(runtime=runtime,metrics=metrics,input=source)
        save(receipt, data)
        pending.remove(name)
    data.update(status='completed',current=None,end=timestamp())
    save(receipt, data)
    save(WORK/'state.json', dict(status='completed',accepted=len(order),time=timestamp()))


if __name__ == '__main__':
    try:
        run()
    except Exception:
        save(WORK/'failure.json',dict(time=timestamp(),traceback=traceback.format_exc()))
        save(WORK/'state.json',dict(status='failed',time=timestamp(),failure='failure.json'))
        raise
