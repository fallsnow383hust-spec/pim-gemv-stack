"""Four independent workloads, bounded globally; no change to simulated hardware."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import threading
import time
from policy import CASES, jobs
from validate_case import validate

ROOT = Path(__file__).resolve().parent
MAIN = Path('/dev/shm/pim-stage541-20261029-v1')
BIN = MAIN/'pim_ooo-stream'
BIN_SHA = 'a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe'
GIB = 1024**3
LOCK = threading.RLock()
ABORT = threading.Event()
STATE = dict(status='starting', completed=[], active={}, planned_formal=176, planned_gates=4)


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def write(path, value):
    p = Path(path)
    t = p.with_suffix(p.suffix+'.tmp')
    t.write_text(json.dumps(value, separators=(',', ':'), allow_nan=False)+'\n')
    t.replace(p)


def sha(path):
    p = Path(path)
    assert p.stat().st_size < 16*1024**2
    return hashlib.sha256(p.read_bytes()).hexdigest()


def identity(pid):
    p = Path('/proc')/str(pid)
    st = (p/'stat').read_text().split(') ', 1)[1].split()
    return dict(pid=pid, start_ticks=int(st[19]), pgid=int(st[2]), sid=int(st[3]),
        command=(p/'cmdline').read_bytes().replace(b'\0', b' ').decode())


def snapshot():
    ours, main = {}, {}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            cmd = (p/'cmdline').read_bytes()
            # Only our exact directory and the existing main task; other projects
            # are not inspected or signalled by this guard.
            target = ours if (str(ROOT)+'/').encode() in cmd else main if (str(MAIN)+'/').encode() in cmd else None
            if target is not None:
                target[p.name] = {l.split(':')[0]: int(l.split()[1])*1024
                    for l in (p/'status').read_text().splitlines()
                    if l.startswith(('VmRSS:', 'VmSwap:', 'VmSize:'))}
        except (OSError, ValueError):
            pass
    def size(root):
        total = 0
        for p in root.rglob('*'):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except FileNotFoundError:
                pass
        return total
    ram, main_ram = size(ROOT), size(MAIN)
    rss = sum(x.get('VmRSS', 0) for x in ours.values())
    avail = next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))
    return dict(time=stamp(), available_memory_bytes=avail, ram_bytes=ram,
        science_rss_bytes=rss, combined_rss_ram=ram+main_ram+rss+sum(x.get('VmRSS', 0) for x in main.values()),
        processes=ours)


def guard(s):
    assert s['available_memory_bytes'] >= 32*GIB, 'system memory reserve'
    assert s['science_rss_bytes']+s['ram_bytes'] < 2*GIB, 'science memory cap'
    assert s['combined_rss_ram'] < 8*GIB, 'combined memory cap'
    assert s['ram_bytes'] < 128*1024**2, 'science RAM file cap'
    assert all(x.get('VmSwap', 0) == 0 and x.get('VmSize', 0) < 4*GIB for x in s['processes'].values()), 'science process memory/swap'
    assert not ABORT.is_set(), 'another worker failed'


def stable_identity(proc, needle):
    for _ in range(100):
        i = identity(proc.pid)
        if needle in i['command'] and 'taskset' not in i['command']:
            return i
        time.sleep(.01)
    raise RuntimeError('child exec identity not stable')


def stop(proc, recorded):
    if proc is None or proc.poll() is not None:
        return
    if recorded is None or identity(proc.pid) != recorded:
        raise RuntimeError('refuse signal without matching child identity')
    os.killpg(recorded['pgid'], signal.SIGTERM)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        assert identity(proc.pid) == recorded
        os.killpg(recorded['pgid'], signal.SIGKILL)
        proc.wait(timeout=5)


def run(settings, job, case, gate=False):
    label = settings['model']+'-'+job['unit']+('-w'+str(job['warmup_iterations']) if job['unit'] not in ('full', 'gate') else '')+'-'+case
    d = ROOT/'runs'/label
    d.mkdir(parents=True, exist_ok=False)
    job = dict(job, producer_result=str(d/'producer.json'))
    c = settings['contracts'][job['kind']]
    cfg = json.loads(json.dumps(settings['config']))
    cfg['physical_layout'] = dict(policy='champsim', seed=None,
        manifest_in=str(ROOT/'layouts'/(settings['model']+'-'+job['kind']+'.json')))
    if case == 'pim_l1':
        cfg['pim'].update(pim_perfect_l1=True, tlb_oracle_normal_lookup=True)
    elif case == 'pim_stlb':
        cfg['pim'].update(pim_perfect_stlb=True, tlb_oracle_normal_lookup=True)
    elif case == 'pc_role_stride':
        cfg['translation_prefetch'].update(policy='pc_role_stride', distance=1)
    write(d/'job.json', job)
    write(d/'config.json', cfg)
    result = dict(status='failed', label=label, started=stamp(), gate=gate, model=settings['model'],
        case=case, job=job, binary_sha256=BIN_SHA, config_sha256=sha(d/'config.json'))
    prod = sim = None
    prod_id = sim_id = None
    fd = None
    started = time.monotonic()
    try:
        assert sha(BIN) == BIN_SHA and sha(Path(settings['mmu'])) == settings['mmu_sha256']
        guard(snapshot())
        fd = os.memfd_create('stage542-executable')
        with BIN.open('rb') as src, os.fdopen(os.dup(fd), 'wb') as dst:
            shutil.copyfileobj(src, dst)
        os.fchmod(fd, 0o700)
        env = dict(os.environ, PIM_HOST_ASYNC_TRACE='0', PIM_HOST_TYPED_TRACE='0', OMP_NUM_THREADS='1')
        with (d/'producer.log').open('wb') as plog, (d/'simulator.log').open('wb') as slog:
            prod = subprocess.Popen(['python3', '-B', str(ROOT/'stream_mixed.py'), str(ROOT/(settings['model']+'.json')), str(d/'job.json')],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=plog, start_new_session=True, env=env)
            prod_id = stable_identity(prod, 'stream_mixed.py')
            sim = subprocess.Popen(['taskset', '-c', str(settings['sim_cpu']), f'/proc/self/fd/{fd}',
                str(d/'config.json'), settings['mmu'], '-', str(d/'output.json')],
                stdin=prod.stdout, stdout=slog, stderr=slog, start_new_session=True, env=env, pass_fds=(fd,))
            prod.stdout.close()
            sim_id = stable_identity(sim, '/proc/self/fd/')
            result['processes'] = dict(producer=prod_id, simulator=sim_id)
            write(d/'launch.json', result['processes'])
            with LOCK:
                STATE['active'][settings['model']] = dict(label=label, processes=result['processes'])
                write(ROOT/'state.json', STATE)
            while prod.poll() is None or sim.poll() is None:
                assert prod.poll() in (None, 0) and sim.poll() in (None, 0), 'child failed'
                assert not ABORT.is_set(), 'another worker failed'
                assert time.monotonic()-started < (900 if gate else 7200), 'case wall limit'
                time.sleep(1)
            assert prod.returncode == sim.returncode == 0
        producer = json.loads((d/'producer.json').read_text())
        output = json.loads((d/'output.json').read_text())
        assert producer['status'] == 'passed' and producer['job'] == job
        metrics = validate(output, c, job, case)
        metrics['warmup_iterations'] = job['warmup_iterations']
        if gate:
            expected = settings['gate_expected']
            assert output['summary']['measurement'] == expected['measurement'], 'parallel transport gate measurement mismatch'
            assert output['summary']['cycles'] == expected['cycles'], 'parallel gate whole cycles mismatch'
        write(d/'metrics.json', metrics)
        result.update(status='validated', metrics=metrics, output_sha256=sha(d/'output.json'),
            producer_sha256=sha(d/'producer.json'), input_contract_sha256=settings['contract_sha256'][job['kind']],
            layout_sha256=metrics['layout_sha256'], gate_equivalent=gate)
    except BaseException as exc:
        result['error'] = repr(exc)
        ABORT.set()
        for proc, ident in ((sim, sim_id), (prod, prod_id)):
            stop(proc, ident)
    finally:
        if fd is not None:
            os.close(fd)
        result.update(ended=stamp(), seconds=time.monotonic()-started,
            producer_rc=None if prod is None else prod.poll(), simulator_rc=None if sim is None else sim.poll(),
            all_children_reaped=(prod is None or prod.poll() is not None) and (sim is None or sim.poll() is not None))
        write(d/'result.json', result)
        with LOCK:
            STATE['active'].pop(settings['model'], None)
            if result['status'] == 'validated':
                STATE['completed'].append(dict(label=label, gate=gate, cycles=result['metrics']['cycles'], result_sha256=sha(d/'result.json')))
            write(ROOT/'state.json', STATE)
    if result['status'] != 'validated':
        raise RuntimeError(result['error'])
    return result


def work(settings, gates_only):
    if gates_only:
        c = settings['contracts']['pilot']
        run(settings, dict(c['job'], unit='gate', kind='pilot', warmup_iterations=1), 'baseline', True)
    else:
        for job in jobs(settings):
            for case in CASES:
                run(settings, job, case)


def monitor(done):
    with (ROOT/'resources.jsonl').open('x') as log:
        while not done.is_set():
            try:
                s = snapshot()
                log.write(json.dumps(s, separators=(',', ':'))+'\n')
                log.flush()
                write(ROOT/'resources-current.json', s)
                guard(s)
                if time.monotonic()-START >= 36*3600:
                    raise RuntimeError('queue wall limit')
            except BaseException as exc:
                write(ROOT/'resource-failure.json', dict(time=stamp(), error=repr(exc)))
                ABORT.set()
                return
            done.wait(5)


if __name__ == '__main__':
    START = time.monotonic()
    resource.setrlimit(resource.RLIMIT_AS, (4*GIB, 4*GIB))
    resource.setrlimit(resource.RLIMIT_FSIZE, (32*1024**2, 32*1024**2))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    STATE.update(started=stamp(), status='gates')
    write(ROOT/'state.json', STATE)
    settings = [json.loads((ROOT/(name+'.json')).read_text()) for name in json.loads((ROOT/'campaign.json').read_text())['workloads']]
    done = threading.Event()
    mon = threading.Thread(target=monitor, args=(done,))
    mon.start()
    try:
        for gate in (True, False):
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(work, s, gate) for s in settings]
                for f in as_completed(futures):
                    f.result()
            assert not ABORT.is_set()
            with LOCK:
                STATE['status'] = 'running' if gate else 'passed'
                write(ROOT/'state.json', STATE)
    except BaseException as exc:
        ABORT.set()
        STATE.update(status='failed', error=repr(exc))
    finally:
        done.set()
        mon.join()
        STATE['ended'] = stamp()
        write(ROOT/'state.json', STATE)
