"""Isolated finite LATPC-overlap science campaign; old captures are read-only."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import time
from validate_case import validate, need

ROOT = Path('/dev/shm/pim-latpc-science-20261029-v1')
SERVER = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
SOURCE = SERVER / 'scientific-stage517-v3'
BIN = SERVER / 'stage537-scale-pilot-v1/release/pim_ooo'
BIN_SHA = '97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739'
MMU = SERVER / 'stage536-smollm17-pilot-v1/smollm2-17b/mmu.cfg'
MMU_SHA = '2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2'
LOADS = ('atax-2048x3072', 'bicg-2048x3072', 'gesummv-2048', 'gesummv-4096')
CASES = ('baseline', 'pim_l1', 'pim_stlb', 'pc_role_stride')
GIB = 1024**3


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def read(p):
    return json.loads(Path(p).read_text())


def write(p, x):
    p = Path(p)
    q = p.with_suffix(p.suffix + '.tmp')
    q.write_text(json.dumps(x, separators=(',', ':'), allow_nan=False) + '\n')
    q.replace(p)


def sha(p):
    need(Path(p).stat().st_size < 16*1024**2, 'no large-input hashing')
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def file_identity(p):
    s = Path(p).stat()
    return dict(path=str(p), size=s.st_size, mtime_ns=s.st_mtime_ns, inode=s.st_ino, device=s.st_dev)


def process_identity(pid):
    p = Path('/proc') / str(pid)
    st = (p/'stat').read_text().split(') ', 1)[1].split()
    return dict(pid=pid, start_ticks=int(st[19]), pgid=int(st[2]), sid=int(st[3]),
                command=(p/'cmdline').read_bytes().replace(b'\0', b' ').decode())


def snapshot():
    table = {}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            st = (p/'stat').read_text().split(') ', 1)[1].split()
            cmd = (p/'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
            sizes = {line.split(':')[0]: int(line.split()[1])*1024
                     for line in (p/'status').read_text().splitlines()
                     if line.startswith(('VmRSS:', 'VmSwap:', 'VmSize:'))}
            table[int(p.name)] = dict(ppid=int(st[1]), command=cmd, **sizes)
        except (OSError, ValueError):
            pass
    ours = {os.getpid()}
    while True:
        following = {pid for pid, v in table.items() if v['ppid'] in ours}
        if following <= ours:
            break
        ours |= following
    main = {pid for pid, v in table.items() if '/dev/shm/pim-stage541-20261029-v1/' in v['command']}
    def tree_size(root):
        total = 0
        for p in root.rglob('*'):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except FileNotFoundError:
                pass  # The other campaign's collector may remove its RAM cache.
        return total
    used = tree_size(ROOT)
    available = next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()
                     if l.startswith('MemAvailable:'))
    main_ram = Path('/dev/shm/pim-stage541-20261029-v1')
    main_bytes = tree_size(main_ram) if main_ram.exists() else 0
    return dict(time=stamp(), available_memory=available, ram_bytes=used,
                disk_free=shutil.disk_usage(SERVER).free,
                own_rss=sum(table.get(p, {}).get('VmRSS', 0) for p in ours),
                combined_rss_ram=sum(table.get(p, {}).get('VmRSS', 0) for p in ours | main)+used+main_bytes,
                processes={str(p): table[p] for p in ours if p in table})


def guard(s):
    need(s['available_memory'] >= 32*GIB, 'MemAvailable below 32 GiB')
    need(s['own_rss'] + s['ram_bytes'] < 2*GIB, 'science RSS+RAM reached 2 GiB')
    need(s['combined_rss_ram'] < 8*GIB, 'combined science and Stage541 reached 8 GiB')
    need(s['ram_bytes'] < 128*1024**2, 'science RAM files reached 128 MiB')
    need(all(v.get('VmSwap', 0) == 0 for v in s['processes'].values()), 'science process swap')
    # No persistent server files are created. No lowered disk-reserve claim.


def child_limits():
    resource.setrlimit(resource.RLIMIT_AS, (4*GIB, 4*GIB))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16*1024**2, 16*1024**2))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.sched_setaffinity(0, {4})


def source_contract(load, kind):
    d = SOURCE / load / kind
    cv = read(d/'capture-validation.json')
    conversion = read(d/'conversion.json')
    hashes = read(d/'trace-hashes.json')
    need(cv['status'] == 'passed' and cv['gzip'] == 'passed', 'source capture not validated')
    need((cv['warmup'], cv['measured']) == ((1, 1) if kind == 'pilot' else (8, 32)), 'source ROI mismatch')
    trace = d/'mixed-v12.jsonl.gz'
    with gzip.open(trace, 'rt') as f:
        header, vm = json.loads(next(f)), json.loads(next(f))
        need(header['schema'] == 'pim-mixed-trace-v12' and vm['event'] == 'VM_MAP', 'trace framing')
        seen_pim = None
        for i, line in enumerate(f):
            if '"event":"PIM_OP"' in line:
                seen_pim = json.loads(line)
                break
            if i > 200000:
                raise ValueError('bounded PIM operand probe exceeded')
    need(seen_pim is not None, 'missing actual PIM operands')
    markers = [json.loads(line) for line in (d/'markers.jsonl').read_text().splitlines()]
    need(markers[0]['memory_widths_exact'], 'missing exact CPU widths')
    need(cv['total_instructions'] == conversion['total_instructions'], 'source count mismatch')
    need(cv['pim_instructions'] == conversion['pim_instructions'], 'source PIM count mismatch')
    windows = conversion['decode_windows']
    need(len(windows) == cv['warmup'] + cv['measured'], 'window count mismatch')
    ops = [m for m in markers if m['event'] == 'PIM_GEMV_BEGIN']
    need(len(ops) == 2*len(windows), 'each repetition must contain both GEMVs')
    per_window = []
    for w in windows:
        calls = [m for m in ops if w['begin_event_seq'] <= m['seq'] < w['end_event_seq']]
        need(len(calls) == 2 and all(m['m'] % 32 == m['k'] % 32 == 0 for m in calls), 'unsupported GEMV geometry')
        per_window.append(sum((m['m']//32)*(m['k']//32) for m in calls))
    need(sum(per_window) == cv['pim_instructions'], 'marker geometry/PIM conservation')
    n = cv['total_instructions']
    warm = conversion['measurement_begin_event_seq']
    need(header['measurement_begin_event_seq'] == warm, 'ROI header mismatch')
    measured_pim = sum(p for p, w in zip(per_window, windows) if w['phase'] == 'measured')
    job = dict(unit='whole-scientific-kernel', begin=warm, end=n, warmup_begin=0,
               expected_pim=measured_pim, warmup_layers=None)
    return dict(model=load, kind=kind, trace=str(trace), source_identity=file_identity(trace),
                source_hashes=hashes, capture_validation=cv, conversion=conversion,
                markers_sha256=sha(d/'markers.jsonl'), first_pim=seen_pim,
                page_count=sum(s['length']//s['page_size'] for s in vm['segments']),
                header=header, vm=vm, job=job)


def config(case, layout, create):
    cfg = read(ROOT/'baseline-template.json')
    cfg['schema'] = 'latpc-science-full-pages-v1'
    cfg['scope'] = 'LATPC-overlap PolyBench-inspired scientific kernels; complete repetitions, not decode tokens'
    cfg['assumptions']['pim_address_contract'] = 'All operand pages through timed translation; captured complete CPU/PIM scientific execution'
    cfg['physical_layout'] = dict(policy='champsim', seed=None,
                                  **{('manifest_out' if create else 'manifest_in'): str(layout)})
    cfg['simulation'] = dict(max_cycles=2000000000, summary_only=True)
    if case == 'pim_l1':
        cfg['pim'].update(pim_perfect_l1=True, tlb_oracle_normal_lookup=True)
    elif case == 'pim_stlb':
        cfg['pim'].update(pim_perfect_stlb=True, tlb_oracle_normal_lookup=True)
    elif case == 'pc_role_stride':
        cfg['translation_prefetch'].update(policy='pc_role_stride', distance=1)
    else:
        need(case == 'baseline', 'unexpected case')
    return cfg


def stop(proc, ident):
    if proc.poll() is not None:
        return
    need(process_identity(proc.pid) == ident, 'refuse to signal changed process identity')
    os.killpg(ident['pgid'], signal.SIGTERM)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        need(process_identity(proc.pid) == ident, 'refuse KILL after identity change')
        os.killpg(ident['pgid'], signal.SIGKILL)
        proc.wait(timeout=5)


def run_one(contract, case, gate=False):
    label = contract['model'] + '-' + ('pilot' if gate else 'full') + '-' + case
    d = ROOT/'runs'/label
    layout = ROOT/'layouts'/(contract['model']+'-'+contract['kind']+'.json')
    cfg = config(case, layout, case == 'baseline')
    if d.exists():
        # Explicit recovery of the first completed pilot's export-only error.
        # Never rerun an existing directory or accept a simulator failure.
        old = read(d/'result.json')
        need(gate and case == 'baseline' and old['status'] == 'failed'
             and old['returncode'] == 0 and old['error'] == "KeyError('pim_instructions')",
             'existing case is not the diagnosed export-only failure')
        need(read(d/'config.json') == cfg and read(d/'input-contract.json') == contract,
             'recovery must preserve source/config')
        need(file_identity(contract['trace']) == contract['source_identity'], 'source changed before recovery')
        need(sha(BIN) == BIN_SHA and sha(MMU) == MMU_SHA, 'binary/MMU changed before recovery')
        out = read(d/'output.json')
        metrics = validate(out, contract, contract['job'], case)
        need(out['summary']['pim_issued'] == contract['capture_validation']['pim_instructions'], 'whole PIM count')
        need(metrics['pim_translation_requests'] > 2*contract['job']['expected_pim'], 'full-page requests absent')
        metrics.update(label=label, gate=True, source_trace_sha256=contract['capture_validation']['trace_sha256'],
                       cycle_reduction=0, speedup=1, ipc_speedup=1)
        old_hash = sha(d/'result.json')
        need(not (d/'result-initial-failed.json').exists(), 'refuse duplicate recovery')
        (d/'result-initial-failed.json').write_bytes((d/'result.json').read_bytes())
        write(d/'metrics.json', metrics)
        fixed = {k:v for k,v in old.items() if k != 'error'}
        fixed.update(status='passed', recovered_from_sha256=old_hash,
                     recovery='only corrected whole-run field pim_instructions to pim_issued; no simulator rerun',
                     recovered_at=stamp(), output_sha256=sha(d/'output.json'), metrics_sha256=sha(d/'metrics.json'),
                     input_contract_sha256=sha(d/'input-contract.json'), layout_file_sha256=sha(layout), metrics=metrics)
        write(d/'result.json', fixed)
        return fixed
    d.mkdir(parents=True, exist_ok=False)
    write(d/'config.json', cfg)
    write(d/'input-contract.json', contract)
    need(sha(BIN) == BIN_SHA and sha(MMU) == MMU_SHA, 'binary/MMU changed')
    need(file_identity(contract['trace']) == contract['source_identity'], 'source changed before case')
    proc = None
    ident = None
    start = time.monotonic()
    result = dict(label=label, gate=gate, case=case, status='failed', started=stamp(),
                  binary_sha256=BIN_SHA, mmu_sha256=MMU_SHA, config_sha256=sha(d/'config.json'))
    env = os.environ.copy()
    env.update(PIM_HOST_ASYNC_TRACE='0', PIM_HOST_TYPED_TRACE='0', OMP_NUM_THREADS='1')
    try:
        guard(snapshot())
        with (d/'simulator.log').open('xb') as log, (d/'resources.jsonl').open('x') as resources:
            argv = [str(BIN), str(d/'config.json'), str(MMU), contract['trace'], str(d/'output.json')]
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                    start_new_session=True, env=env, preexec_fn=child_limits)
            ident = process_identity(proc.pid)
            write(d/'launch.json', dict(identity=ident, argv=argv, affinity=[4]))
            result['identity'] = ident
            while proc.poll() is None:
                s = snapshot()
                guard(s)
                write(ROOT/'resources-current.json', s)
                resources.write(json.dumps(s, separators=(',', ':'))+'\n')
                resources.flush()
                need(time.monotonic()-start < (900 if gate else 7200), 'case timeout')
                time.sleep(5)
            need(proc.returncode == 0, 'simulator exit '+str(proc.returncode))
        need(file_identity(contract['trace']) == contract['source_identity'], 'source changed during case')
        out = read(d/'output.json')
        metrics = validate(out, contract, contract['job'], case)
        need(out['summary']['pim_issued'] == contract['capture_validation']['pim_instructions'], 'whole PIM count')
        need(metrics['pim_translation_requests'] > 2*contract['job']['expected_pim'], 'full-page requests absent')
        metrics.update(label=label, gate=gate, source_trace_sha256=contract['capture_validation']['trace_sha256'])
        if case != 'baseline':
            base = read(ROOT/'runs'/(contract['model']+'-full-baseline')/'metrics.json')
            need(metrics['layout_sha256'] == base['layout_sha256'], 'paired layout changed')
            need(metrics['retired'] == base['retired'] and metrics['pim_translation_requests'] == base['pim_translation_requests'], 'paired input mismatch')
            metrics.update(cycle_reduction=1-metrics['cycles']/base['cycles'], speedup=base['cycles']/metrics['cycles'],
                           ipc_speedup=metrics['ipc']/base['ipc'])
        else:
            metrics.update(cycle_reduction=0, speedup=1, ipc_speedup=1)
        write(d/'metrics.json', metrics)
        result.update(status='passed', output_sha256=sha(d/'output.json'), metrics_sha256=sha(d/'metrics.json'),
                      input_contract_sha256=sha(d/'input-contract.json'), layout_file_sha256=sha(layout), metrics=metrics)
    except BaseException as exc:
        result['error'] = repr(exc)
        if proc is not None and ident is not None:
            stop(proc, ident)
    finally:
        result.update(seconds=time.monotonic()-start, completed=stamp(), returncode=None if proc is None else proc.poll())
        write(d/'result.json', result)
    need(result['status'] == 'passed', result)
    return result


def main():
    need(Path(__file__).resolve().parent == ROOT and not ROOT.is_symlink(), 'unexpected workspace')
    os.sched_setaffinity(0, {4})
    (ROOT/'layouts').mkdir(exist_ok=True)
    write(ROOT/'plan.json', dict(time=stamp(), loads=LOADS, cases=CASES, gates=4, formal=16,
          scope='4 complete scientific kernels; 8 warmup + 32 measured actual repetitions; same full_pages hardware as LLM',
          limits=dict(own_rss_ram_gib=2, combined_stage541_rss_ram_gib=8, mem_available_gib=32,
                      ram_files_mib=128, process_as_gib=4, cpu=4, max_parallel=1,
                      gate_seconds=900, case_seconds=7200, total_hours=36, persistent_server_files=0),
          exclusions=['LATPC GPU numbers are not target PIM MPKI', 'no MVT implementation in this batch',
                      'no PIM data/PTE shared contention', 'not official unmodified PolyBench scores']))
    state = dict(time=stamp(), status='preparing', completed=[], formal_planned=16, gates_planned=4)
    write(ROOT/'state.json', state)
    started = time.monotonic()
    try:
        contracts = {}
        for load in LOADS:
            for kind in ('pilot', 'capture'):
                guard(snapshot())
                contracts[load, kind] = source_contract(load, kind)
        for gate, kind, cases in [(True, 'pilot', ('baseline',)), (False, 'capture', CASES)]:
            for load in LOADS:
                for case in cases:
                    need(time.monotonic()-started < 36*3600, 'campaign timeout')
                    state.update(status='running', current=dict(load=load, kind=kind, case=case), time=stamp())
                    write(ROOT/'state.json', state)
                    row = run_one(contracts[load, kind], case, gate)
                    state['completed'].append(row)
                    write(ROOT/'state.json', state)
        state.update(status='passed', current=None, time=stamp())
    except BaseException as exc:
        state.update(status='failed', error=repr(exc), time=stamp())
    write(ROOT/'state.json', state)


if __name__ == '__main__':
    main()
