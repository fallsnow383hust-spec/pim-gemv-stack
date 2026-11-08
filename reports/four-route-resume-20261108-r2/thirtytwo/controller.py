"""Single protected service: six small gates, then 66 individually accepted jobs."""
import copy
import gzip
import hashlib
import hmac
import json
import os
from pathlib import Path
import resource
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback

from common import BIN, STOCK, CASES, CASE_SECONDS, GIB, PORT, SERVER, SPAN, UNIT, assert_oracle, config, read, save, sha, verify_manifest
import replay_base as replay
import gate_base as gate
from transport import Receiver, line
from validate_case import validate

ROOT = Path(__file__).resolve().parent


def unit():
    fields = ['LoadState', 'ActiveState', 'MainPID', 'InvocationID', 'User', 'ControlGroup',
              'LimitAS', 'ExecMainStartTimestampMonotonic', 'RuntimeMaxUSec']
    p = subprocess.run(['systemctl', '--user', 'show', UNIT] + sum((['-p', k] for k in fields), []),
                       capture_output=True, text=True, timeout=10)
    return dict(x.split('=', 1) for x in p.stdout.splitlines() if '=' in x)


def trace_bytes():
    # Historical inputs are charged from prior approved receipts; historical
    # walkers are stat-only. New bounded files are measured, never old input reads.
    b = read(ROOT / 'budget.json')
    historic = b['base_input_bytes'] + b['local_old_walker_bytes']
    for name, expected in b['server_old_walkers'].items():
        assert Path(name).stat().st_size == expected
        historic += expected
    new = sum(f.stat().st_size for f in ROOT.rglob('walk-events.bin*') if f.is_file())
    new += sum(f.stat().st_size for f in ROOT.rglob('gate.jsonl.gz'))
    return historic + new


def pre_case(accepted):
    # One active raw walker (<128 MiB), its local copy (<128 MiB), compression
    # compressed copies on both ends (<128 MiB each), plus 256 MiB reserve.
    local_archives = sum(x['walker_gzip_bytes'] for x in accepted)
    total = trace_bytes() + local_archives + (768 << 20)
    assert total < 8 * GIB, 'trace retention budget insufficient; no next case'
    while True:
        samples=[]
        for i in range(3):
            if i and replay.STOP.wait(10):raise RuntimeError('guard stopped admission')
            samples.append(replay.resource_sample())
        if all(row['available']>=50*GIB for row in samples):
            return dict(total_with_allowance=total,samples=samples)
        save(ROOT/'admission-wait.json',dict(time=time.time(),samples=samples))
        if replay.STOP.wait(10):raise RuntimeError('guard stopped admission')



def run_gates():
    out = {}
    base = read(ROOT / 'gate.json')
    for case in CASES:
        assert not replay.STOP.is_set()
        d = ROOT / ('gate-' + case)
        d.mkdir()
        spec = copy.deepcopy(base)
        spec['settings']['config'] = config(spec['settings'], case)
        save(d / 'gate.json', spec)
        for name in ['experiment', 'stock', 'gate.jsonl.gz']:
            os.link(ROOT / name, d / name)
        gate.ROOT = d
        sys.argv = ['gate_base.py']
        gate.main()
        for mode in ('stock', 'observed'):
            output_path=d / ('gate-' + mode) / 'output.json'
            assert output_path.stat().st_size < 128 << 20
            result = json.loads(output_path.read_text('utf-8'))
            validate(result, spec['settings'], spec['job'], case)
            assert_oracle(result,case)
        out[case] = read(d / 'gate-verification.json')
        save(ROOT / 'gates-progress.json', dict(completed=list(out), planned=list(CASES)))
    save(ROOT / 'gates-verified.json', dict(status='passed', cases=out, full_performance_result=False))


def pack_walker(d):
    raw, packed = d / 'walk-events.bin', d / 'walk-events.bin.gz'
    assert raw.stat().st_size < 128 << 20
    with raw.open('rb') as f, packed.open('xb') as sink:
        with gzip.GzipFile(fileobj=sink, mode='wb', compresslevel=6, mtime=0) as g:
            shutil.copyfileobj(f, g, 1 << 20)
    h = hashlib.sha256()
    size = 0
    with gzip.open(packed, 'rb') as f:
        while b := f.read(1 << 20):
            h.update(b)
            size += len(b)
    assert size == raw.stat().st_size and h.hexdigest() == read(d / 'sha256.json')['walk-events.bin']
    assert packed.stat().st_size < 128 << 20
    r = dict(raw_bytes=size, raw_sha256=h.hexdigest(), gzip_bytes=packed.stat().st_size,
             gzip_sha256=sha(packed), lossless_verified=True)
    save(d / 'walker-pack.json', r)
    return r


def main():
    assert str(ROOT) == SERVER
    verify_manifest(ROOT)
    u = unit()
    assert int(u['MainPID']) == os.getpid() and u['User'] == 'xfy'
    assert u['ControlGroup'] == '/user.slice/user-1001.slice/user@1001.service/app.slice/' + UNIT and int(u['LimitAS']) == 128 * GIB
    assert u['RuntimeMaxUSec'] in ('2d', '48h', '172800s')
    start = int(u['ExecMainStartTimestampMonotonic']) / 1e6
    assert 0 < start <= time.monotonic() < start + SPAN
    replay.END_MONO = min(start + SPAN, time.monotonic()+1794195779.697194-time.time())
    replay.END = time.time() + replay.END_MONO - time.monotonic()
    overall_deadline_monotonic=replay.END_MONO
    overall_deadline_utc=replay.END
    # The missing baseline keeps its original two-hour activation-to-audit cap.
    replay.END_MONO=min(overall_deadline_monotonic,time.monotonic()+1794120039.3404503-time.time())
    replay.END=time.time()+replay.END_MONO-time.monotonic()
    replay.ROOT = ROOT
    with (ROOT / 'controller.once').open('x') as f:
        f.write(str(time.time()))
    window = dict(start_utc=overall_deadline_utc-(overall_deadline_monotonic-start), deadline_utc=overall_deadline_utc, baseline_deadline_utc=replay.END,
                  start_monotonic=start, deadline_monotonic=replay.END_MONO,
                  unit=UNIT, invocation=u['InvocationID'], controller=replay.ident(os.getpid()))
    save(ROOT / 'activation-window.json', window)
    assert sha(ROOT / 'experiment') == BIN and sha(ROOT / 'stock') == STOCK
    settings = read(ROOT / 'settings.json')
    assert sha(Path(settings['mmu'])) == settings['mmu_sha256']
    replay.resource_sample()
    threading.Thread(target=replay.guard, daemon=True).start()
    pre_case([])
    run_gates()
    jobs = read(ROOT / 'jobs.json')
    key = (ROOT / 'replay-session.key').read_bytes().hex()
    assert len(key) == 64
    accepted = []
    with socket.socket() as server:
        server.bind(('127.0.0.1', PORT))
        server.listen(1)
        server.settimeout(1)
        save(ROOT / 'listener.json', dict(port=PORT, window=window, controller=replay.ident(os.getpid())))
        for job in jobs:
            name = job['name']
            save(ROOT / 'pre-case.json', dict(job=name, evidence=pre_case(accepted)))
            idle_until=min(replay.END_MONO,time.monotonic()+600)
            while True:
                assert not replay.STOP.is_set() and time.monotonic()<idle_until, 'sender absent for ten minutes'
                try:
                    conn, _ = server.accept()
                    break
                except socket.timeout:
                    continue
            conn.settimeout(15)
            req = line(conn)
            assert req['job'] == name and hmac.compare_digest(req['token'], key)
            deadline = min(replay.END_MONO, time.monotonic() + CASE_SECONDS)
            transport = {}
            stream = Receiver(server, conn, name, key, replay.STOP, deadline, transport)
            chosen = copy.deepcopy(settings)
            chosen['config'] = config(settings, job['case'])
            try:
                replay.run_job(stream, job, chosen)
            finally:
                stream.close()
            d = ROOT / 'runs' / name
            save(d / 'transport.json', transport)
            assert not replay.STOP.is_set() and time.monotonic()<replay.END_MONO
            packed = pack_walker(d)
            save(d / 'ready-to-collect.json', dict(status='ready', walker=packed))
            # Sender collects, independently audits and losslessly archives before
            # acknowledging. Never starts another case while acceptance is pending.
            ack = ROOT / 'acceptance' / (name + '.json')
            until = min(replay.END_MONO, time.monotonic() + 1800)
            while not ack.exists():
                assert not replay.STOP.is_set() and time.monotonic() < until, 'acceptance timeout'
                replay.STOP.wait(1)
            a = read(ack)
            assert a['job'] == name and a['status'] == 'accepted'
            assert a['walker_gzip_sha256'] == packed['gzip_sha256']
            assert a['walker_raw_sha256'] == packed['raw_sha256'] and a['walker_gzip_bytes'] == packed['gzip_bytes']
            # Only this new task's verified duplicate files, never historical data.
            for p, expected in [(d/'walk-events.bin', packed['raw_sha256']),
                                (d/'walk-events.bin.gz', packed['gzip_sha256'])]:
                assert p.resolve().parent == d.resolve() and sha(p) == expected
                p.unlink()
            save(d / 'archive-location.json', a)
            accepted.append(a)
            if job['case']=='baseline':
                replay.END_MONO=overall_deadline_monotonic
                replay.END=overall_deadline_utc
            save(ROOT / 'completed.json', dict(jobs=[x['job'] for x in accepted], total=len(jobs)))
    save(ROOT / 'result.json', dict(status='complete', accepted=len(accepted), at=time.time()))


if __name__ == '__main__':
    os.sched_setaffinity(0, {2})
    resource.setrlimit(resource.RLIMIT_AS, (128*GIB, 128*GIB))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        main()
    except BaseException:
        save(ROOT / 'failure.json', dict(at=time.time(), error=traceback.format_exc()))
        raise
    finally:
        replay.STOP.set()
