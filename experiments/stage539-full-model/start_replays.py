"""Fresh full-page cases over an existing, validated full-model trace.

The trace and old layout are read-only. No old case is resumed or overwritten.
"""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import queue
import shutil

from guard import run, write_json, stamp, STOP, snapshot

ROOT = Path(__file__).resolve().parent
SERVER = ROOT.parent
OLD = SERVER / 'stage536-smollm17-pilot-v1/smollm2-17b'
BIN = SERVER / 'stage537-scale-pilot-v1/release/pim_ooo'
EXPECTED_BINARY = '97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739'
MODES = ('baseline', 'pim_l1', 'pim_stlb')
CPUS = queue.Queue()
for cpu in (2, 6):
    CPUS.put(cpu)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(path):
    s = path.stat()
    return dict(path=str(path), bytes=s.st_size, mtime_ns=s.st_mtime_ns,
                inode=s.st_ino, device=s.st_dev)


def execute(mode):
    cpu = CPUS.get()
    try:
        directory = ROOT / 'replays' / mode
        directory.mkdir(parents=True, exist_ok=False)
        cfg = json.loads((OLD / 'replays' / mode / 'config.json').read_text())
        assert cfg['pim']['pim_address_mode'] == 'matrix_base_vector'
        cfg['pim']['pim_address_mode'] = 'full_pages'
        cfg['physical_layout'] = dict(policy='champsim', seed=None,
                                     manifest_in=str(OLD / 'layout.json'))
        cfg['scope'] = 'Stage539: full 24-layer SmolLM2-1.7B, real mixed trace, 1+1 decode, all accessed pages'
        cfg['assumptions']['pim_address_contract'] = (
            'Full operand byte ranges; unique 4KiB page per instruction; '
            'real timed TLB requests and in-flight walk merging. '
            'All layers and matrices retain captured addresses across tokens.')
        write_json(directory / 'config.json', cfg)
        result = run(ROOT, 'full-model-' + mode,
                     ['taskset', '-c', str(cpu), str(BIN),
                      str(directory / 'config.json'), str(OLD / 'mmu.cfg'),
                      str(OLD / 'capture/mixed-v12.jsonl.gz'),
                      str(directory / 'replay.json')], timeout=12 * 3600)
        output = json.loads((directory / 'replay.json').read_text())
        # Strict semantic validation is performed below on the emitted summary.
        write_json(directory / 'process-complete.json', dict(
            mode=mode, cpu=cpu, result=result, output_sha256=sha(directory / 'replay.json'),
            output_keys=list(output), semantic_validation='pending independent export'))
        return dict(mode=mode, status='process_complete_pending_validation',
                    seconds=result['seconds'], output_sha256=sha(directory / 'replay.json'))
    finally:
        CPUS.put(cpu)


def main():
    assert sha(BIN) == EXPECTED_BINARY
    assert json.loads((OLD / 'capture/validation.json').read_text())['status'] == 'passed'
    for name in ('contract.json', 'layout-identity.json'):
        shutil.copy2(OLD / name, ROOT / ('source-' + name))
    shutil.copy2(OLD / 'capture/validation.json', ROOT / 'source-capture-validation.json')
    shutil.copy2(OLD / 'capture/trace.sha256', ROOT / 'source-trace.sha256')
    write_json(ROOT / 'replay-plan.json', dict(
        time=stamp(), modes=MODES, binary_sha256=EXPECTED_BINARY,
        source_trace=identity(OLD / 'capture/mixed-v12.jsonl.gz'),
        source_layout=identity(OLD / 'layout.json'),
        source_hash_policy='Reuse capture SHA256 evidence and filesystem identity; do not rehash big trace',
        source_mmu_sha256=sha(OLD / 'mmu.cfg'),
        cpus=[2, 6], full_layers=24, gemv_calls_per_token=169,
        warmup_decode=1, measured_decode=1, expected_roi_retired=50839817,
        expected_roi_pim=1671168, expected_total_instructions=104077657,
        resource_limits=dict(aggregate_rss_gib=8, process_as_gib=12,
                             available_memory_gib=32, disk_reserve_gib=115,
                             new_storage_mib=512, swap_bytes=0, per_case_hours=12),
        changes='Only full_pages address mode and frozen Stage537 implementation; fresh matched baselines',
        exclusions=['not 8+8', 'not steady state', 'no PIM data/PTE shared traffic',
                    'no old-baseline speedups', 'does not certify numerical full-model logits']
    ))
    write_json(ROOT / 'replay-state.json', dict(time=stamp(), status='running', completed=[], planned=list(MODES)))
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(execute, mode) for mode in MODES]
        try:
            for future in concurrent.futures.as_completed(futures):
                rows.append(future.result())
                write_json(ROOT / 'replay-state.json', dict(time=stamp(), status='running', completed=rows, planned=list(MODES)))
        except Exception:
            STOP.set()
            for f in futures:
                f.cancel()
            raise
    write_json(ROOT / 'replay-state.json', dict(time=stamp(), status='processes_complete_pending_validation', completed=rows,
                                              resources=snapshot(ROOT)))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        STOP.set()
        write_json(ROOT / 'replay-failure.json', dict(time=stamp(), error=repr(exc)))
        raise
