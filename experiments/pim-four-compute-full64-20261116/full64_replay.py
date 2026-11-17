"""Run the two matched full-token ChampSim configurations on one continuous capture."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import traceback

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO/'experiments/champsim-tlb-oracles-20261116'))
from full64_capture import ADMISSION, DATA, RESERVE, ROOT, at, available, envelope, load, need, save, sha, start_unit
from full_decode import Normalizer, identity, jobs, metadata, normalize_rows, raw_input, trace_header, vm_inventory
from oracle_worker import HOST_ENV, capacities, heartbeat, inspect_variant
from ram_workspace import HostMemoryReserveReached, monitored
from strata_campaign import BIN, HASHES, MMU, PIPE, inspect_case
from timing_input import CONTRACT_SHA

ROLES = {'baseline': (6, 10), 'mshr-release': (8, 12)}
WARMUPS = ('token1', 'layer1', 'layer4')
RAW = DATA / 'native.jsonl.zst'
CONTRACT = REPO / 'reports/qwen32b-capture-20261102/input-contract.json'
COMBO = ROOT / 'mshr-release.cfg'
COMBO_SHA = '16dc6aac95d19d5791714b71db1f5daf0a393da5175355e99ae5bdb8a527197d'


def unit(role, attempt=None):
    kind = 'timing' if attempt is None else 'input-' + attempt.name
    return f'pim-full64-{role}-{kind}-20261117'


def check_configs():
    for path in (BIN, PIPE, MMU):
        need(sha(path) == HASHES[path], 'simulator or baseline config changed: '+path.name)
    need(sha(CONTRACT) == CONTRACT_SHA, 'model input contract changed')
    need(sha(COMBO) == COMBO_SHA and Path(HOST_ENV['LD_PRELOAD']).is_file(), 'Oracle or allocator unavailable')


def configure():
    fields = dict(line.split() for line in MMU.read_text().splitlines() if line.strip())
    fields.update(l1_mshrs='1088', stlb_mshrs='1088', pwc_leaf_wait_release='1')
    cfg = ''.join(f'{key} {val}\n' for key, val in fields.items()).encode()
    need(hashlib.sha256(cfg).hexdigest() == COMBO_SHA, 'Oracle differs from accepted seven-window configuration')
    if not COMBO.exists():
        with COMBO.open('xb') as stream:
            stream.write(cfg)
    check_configs()


def describe():
    receipt = load(DATA/'capture.json')
    need(receipt['status'] == 'capture_complete' and RAW.stat().st_size == receipt['compressed']['bytes'],
         'full capture has not been finalized')
    for name, digest in receipt['metadata_sha256'].items():
        need(sha(DATA/name) == digest, 'capture metadata changed: '+name)
    markers = [json.loads(line) for line in (DATA/'markers.jsonl').read_bytes().splitlines()]
    inv = load(DATA/'inventory.json')
    plan, calls, ends = metadata(markers, inv, load(DATA/'workload.json'), load(CONTRACT),
                                 require_full=True, routing=load(DATA/'routing.json'))
    vm = vm_inventory(inv, calls)
    return receipt, inv, plan, calls, ends, vm


def feed(role, warm, folder):
    envelope(unit(role, folder), ROLES[role][1])
    need(folder.parent == ROOT/role/warm and folder.name.isdecimal(), 'unassigned input destination')
    # Open the pipe first so a metadata rejection promptly becomes EOF for the simulator.
    with (folder/'input.fifo').open('wb', buffering=1 << 20) as out:
        receipt, inv, plan, calls, ends, vm = describe()
        job = next(row for row in jobs(plan) if row['warmup'] == warm)
        head = trace_header(plan, inv, vm, job, [RAW])
        pages = {base // 4096 for _, base in head['instruction_pages']}
        source_id = identity(RAW)
        digest = hashlib.sha256()
        def emit(data):
            out.write(data)
            digest.update(data)
        def progress(seq, counts):
            save(folder/'input-progress.json', dict(time=at(), source_records=seq, counts=counts))
        for row in (head, vm):
            emit(json.dumps(row, separators=(',', ':')).encode()+b'\n')
        out.flush()
        with raw_input([RAW]) as src:
            counts = normalize_rows(src, emit, Normalizer(head['register_full_to_dense']), job, plan,
                                    calls, ends, vm, code_pages=pages, progress=progress)
        out.flush()
        need(identity(RAW) == source_id, 'capture replaced during replay')
    save(folder/'input.json', dict(job=job, counts=counts, submitted_sha256=digest.hexdigest(),
        compressed_sha256=receipt['compressed']['sha256'], source_identity=source_id,
        inventory_counts=[sum(row['length']//4096 for row in vm['segments']), len(pages)]))


def active(name):
    return subprocess.run(['systemctl', '--user', 'is-active', '--quiet', name+'.service']).returncode == 0


def admit(role, warm, folder):
    other = next(name for name in ROLES if name != role)
    while True:
        with (ROOT/'admission.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            peer = ROOT/other/'state.json'
            state = load(peer) if peer.exists() else {}
            busy = (state.get('status') == 'starting' and active(unit(other))
                    and not heartbeat(Path(state['attempt'])/'sim.log'))
            free = available()
            if free >= ADMISSION and not busy:
                save(ROOT/role/'state.json', dict(status='starting', warmup=warm, attempt=str(folder),
                     available=free, admission=ADMISSION, time=at()))
                return
            save(ROOT/role/'state.json', dict(status='waiting_for_capacity', warmup=warm, available=free,
                                              peer_initializing=busy, time=at()))
        time.sleep(4)


def run_case(role, warm, folder, cg, job):
    admit(role, warm, folder)
    os.mkfifo(folder/'input.fifo', 0o600)
    cfg = MMU if role == 'baseline' else COMBO
    cmd = [str(BIN), str(PIPE), str(cfg), '-', str(folder/'output.json')]
    bash = 'exec ' + shlex.join(cmd) + ' < ' + shlex.quote(str(folder/'input.fifo'))
    env = {**os.environ, **HOST_ENV, 'PIM_HOST_ASYNC_TRACE': '0', 'PIM_HOST_TYPED_TRACE': '0',
           'PIM_HOST_INSTRUCTION_LIMIT': str(job['end']-job['warmup_begin'])}
    # The producer and simulator have separate 1-core quotas; both consume the same immutable trace.
    producer = unit(role, folder)
    start_unit(producer, ROLES[role][1], HERE, 'feed', role, warm, str(folder))
    try:
        runtime = monitored(['/bin/bash','-c',bash], folder/'sim.log', cg, env=env,
            state=folder/'runtime.json', label=role+'/'+warm, reserve_bytes=RESERVE, timeout=float('inf'))
        # On a successful simulator exit the feeder may still be publishing its digest.
        while not (folder/'input.json').exists() and active(producer):
            time.sleep(.5)
        input_info = load(folder/'input.json')
    finally:
        if active(producer):
            subprocess.run(['systemctl','--user','stop',producer+'.service'], check=True)
    need(input_info['job'] == job, 'incorrect submitted measurement limits')
    l1, stlb = capacities(role)
    metrics = inspect_case(folder, job, None, l1_mshrs=l1, stlb_mshrs=stlb,
                           inventory_counts=tuple(input_info['inventory_counts']))
    inspect_variant(folder/'output.json', load(folder/'output.json')['summary'], role)
    return dict(attempt=str(folder.relative_to(ROOT)), time=at(), input=input_info, metrics=metrics,
                runtime=runtime, pipeline_sha256=sha(PIPE), mmu_sha256=sha(cfg), binary_sha256=sha(BIN))


def pair(warm):
    with (ROOT/'pair.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        paths = [ROOT/role/warm/'accepted.json' for role in ROLES]
        if not all(path.exists() for path in paths):
            return
        base, oracle = [load(path) for path in paths]
        need(base['input'] == oracle['input'], 'different measured inputs in pair')
        need(base['binary_sha256'] == oracle['binary_sha256'] and base['pipeline_sha256'] == oracle['pipeline_sha256'],
             'different simulator or pipeline in pair')
        base_out, oracle_out = (ROOT/record['attempt']/'output.json' for record in (base, oracle))
        for entry, output in ((base, base_out), (oracle, oracle_out)):
            need(sha(output) == entry['metrics']['output_sha256'], 'accepted simulation result changed')
        result = inspect_variant(oracle_out, load(base_out)['summary'], 'mshr-release')
        save(ROOT/('paired-'+warm+'.json'), dict(warmup=warm, measurement_layers=64, time=at(), **result,
             input_sha256=base['input']['submitted_sha256'], baseline_output_sha256=sha(base_out)))


def run(role):
    directory = ROOT/role
    directory.mkdir(mode=0o700, exist_ok=True)
    cg = envelope(unit(role), ROLES[role][0])
    check_configs()
    save(directory/'state.json', dict(status='waiting_for_full_capture', time=at(), order=WARMUPS))
    while not (DATA/'capture.json').exists():
        need(not any((ROOT/name).exists() for name in ('capture-failure.json','spool-failure.json')),
             'capture failed; consult original evidence')
        need(active('pim-qwen32b-full64-capture-20261117') or (DATA/'capture.json').exists(),
             'capture service exited without an accepted full trace')
        time.sleep(10)
    _, _, plan, _, _, _ = describe()
    scheduled = {row['warmup']: row for row in jobs(plan)}
    for warm in WARMUPS:
        window = directory/warm
        window.mkdir(exist_ok=True)
        receipt = window/'accepted.json'
        if receipt.exists():
            old = load(receipt)
            need(sha(ROOT/old['attempt']/'output.json') == old['metrics']['output_sha256'], 'changed accepted result')
        while not receipt.exists():
            attempt = window/str(time.time_ns())
            attempt.mkdir()
            try:
                save(receipt, run_case(role, warm, attempt, cg, scheduled[warm]))
            except HostMemoryReserveReached as exc:
                save(attempt/'interruption.json', dict(available=exc.available, reserve=RESERVE, time=at()))
                save(directory/'state.json', dict(status='interrupted_for_memory', warmup=warm, attempt=str(attempt), time=at()))
                time.sleep(30)
            except Exception:
                save(attempt/'failure.json', dict(traceback=traceback.format_exc(), time=at()))
                raise
        save(directory/'state.json', dict(status='accepted', warmup=warm, time=at()))
        pair(warm)
    save(directory/'state.json', dict(status='completed', accepted=list(WARMUPS), time=at()))


if __name__ == '__main__':
    mode, *args = sys.argv[1:]
    if mode == 'start':
        configure()
        for name, (core, _) in ROLES.items():
            if not active(unit(name)) and not (ROOT/name/'state.json').exists():
                start_unit(unit(name), core, HERE, 'run', name)
    elif mode == 'run' and args[0] in ROLES:
        try:
            run(args[0])
        except Exception:
            save(ROOT/args[0]/'state.json', dict(status='failed', time=at(), traceback=traceback.format_exc()))
            raise
    elif mode == 'feed' and args[0] in ROLES and args[1] in WARMUPS:
        target = Path(args[2]).resolve()
        try:
            feed(args[0], args[1], target)
        except Exception:
            save(target/'feed-failure.json', dict(time=at(), traceback=traceback.format_exc()))
            raise
    else:
        raise ValueError('invalid replay command')
