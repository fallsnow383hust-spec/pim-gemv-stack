"""Admission for the already authorized, deadline-only continuation. No launch here."""
import hashlib
import json
import os
import pathlib
import subprocess
import time

GIB = 1 << 30
OLD_END = 1793784720.0
END = 1793797200.0
OLD_ROOT = '/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-v1'
NEW_ROOT = '/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-cont1'
OLD_UNIT = 'pim-qwen32b-replay-20261104.service'
NEW_UNIT = 'pim-qwen32b-replay-cont1-20261104.service'
OLD_INVOCATION = 'fb7afab869b94e8894f37414ec39e4c6'
OLD_PORT = 17736
PORT = 17737
REPORT_NAME = 'qwen32b-replay-continuation-20261104'
BINARY_SHA = '081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3'
VALIDATOR_SHA = '233a12f9b460865460bedc55dffc343b2b0f4642f905ff30e89d76d0d16ba372'


def read_small(path):
    path = pathlib.Path(path)
    if not path.exists():
        return None
    assert path.stat().st_size < 8 * 1024 * 1024, str(path)
    return json.loads(path.read_text('utf-8-sig'))


def small_sha(path):
    path = pathlib.Path(path)
    assert path.stat().st_size < 8 * 1024 * 1024
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path = pathlib.Path(path)
    with path.open('x', encoding='utf-8') as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
        out.write('\n')


def _unit_state(unit):
    result = subprocess.run(['systemctl', 'show', unit, '-p', 'LoadState', '-p',
                             'ActiveState', '-p', 'SubState', '-p', 'MainPID', '-p',
                             'Result', '-p', 'InvocationID'], capture_output=True,
                            text=True, timeout=10)
    return dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)


def server_snapshot():
    """Read only this run's small receipts and live process/kernel state."""
    root = pathlib.Path(OLD_ROOT)
    jobs = read_small(root / 'jobs.json')
    assert len(jobs) == 14 and len({j['name'] for j in jobs}) == 14
    processes = []
    for proc in pathlib.Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = (proc / 'cmdline').read_bytes().split(b'\0')
            cg = (proc / 'cgroup').read_text()
            # Match path arguments, not a diagnostic script containing a path literal.
            if not (any(a.startswith((OLD_ROOT + '/').encode()) for a in args)
                    or ('/system.slice/' + OLD_UNIT) in cg):
                continue
            fields = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
            processes.append(dict(pid=int(proc.name), command=[a.decode() for a in args if a],
                                  start_ticks=int(fields[19]), pgid=int(fields[2]),
                                  sid=int(fields[3]), cgroup=cg,
                                  affinity=sorted(os.sched_getaffinity(int(proc.name)))))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    cg = pathlib.Path('/sys/fs/cgroup/system.slice') / OLD_UNIT
    cgroup_pids = (cg / 'cgroup.procs').read_text().split() if cg.exists() else []
    listeners = []
    for name in ('tcp', 'tcp6'):
        for row in pathlib.Path('/proc/net', name).read_text().splitlines()[1:]:
            fields = row.split()
            if fields[3] == '0A' and int(fields[1].split(':')[1], 16) in (OLD_PORT, PORT):
                listeners.append(int(fields[1].split(':')[1], 16))
    journal = subprocess.run(['journalctl', '-u', OLD_UNIT, '--since',
                              '2026-11-04 09:31:30 UTC', '--no-pager', '-n', '50', '-o', 'json'],
                             capture_output=True, text=True, timeout=10)
    journal_rows = []
    for line in journal.stdout.splitlines():
        try:
            row = json.loads(line)
            journal_rows.append({k: row.get(k) for k in
                                 ('__REALTIME_TIMESTAMP', 'MESSAGE', 'UNIT', '_SYSTEMD_UNIT',
                                  'INVOCATION_ID', '_SYSTEMD_INVOCATION_ID')})
        except json.JSONDecodeError:
            pass
    cases = {}
    for job in jobs:
        case = root / 'runs' / job['name']
        cases[job['name']] = dict(exists=case.exists(), result=read_small(case / 'result.json'),
                                 producer=read_small(case / 'producer.json'))
    mem = pathlib.Path('/proc/meminfo').read_text()
    disk = os.statvfs(root)
    return dict(at=time.time(), unit=_unit_state(OLD_UNIT), processes=processes,
                cgroup_pids=cgroup_pids, listeners=listeners, jobs=jobs, cases=cases,
                active=read_small(root / 'active.json'), completed=read_small(root / 'completed.json'),
                failure=read_small(root / 'failure.json'), guard_failure=read_small(root / 'guard-failure.json'),
                last_resource=read_small(root / 'resources-current.json'), journal=journal_rows,
                journal_stderr=journal.stderr[-2000:],
                host_available=int(mem.split('MemAvailable:')[1].split()[0]) * 1024,
                disk_free=disk.f_bavail * disk.f_frsize,
                settings_sha256=small_sha(root / 'settings.json'),
                jobs_sha256=small_sha(root / 'jobs.json'),
                gate_sha256=small_sha(root / 'gate-verification.json'),
                validator_sha256=small_sha(root / 'validate_case.py'),
                gate=read_small(root / 'gate-verification.json'),
                build=read_small(root / 'build.json'))


def select_remaining(snapshot, now=None, observed_at=None):
    """Pure admission. observed_at is the caller's completed live SSH read time.

    The absolute run window still uses this host's current UTC clock. A local
    receipt avoids comparing clocks on different hosts for snapshot freshness;
    server-side admission continues to use its own snapshot timestamp.
    """
    now = time.time() if now is None else now
    assert OLD_END <= now < END, 'outside the existing continuation window'
    stamp = snapshot['at'] if observed_at is None else observed_at
    assert 0 <= now - stamp <= 60, 'stale or future observation on the checking host'
    unit = snapshot['unit']
    assert unit.get('ActiveState') in ('inactive', 'failed'), unit
    assert int(unit.get('MainPID', '-1')) == 0, unit
    assert not unit.get('InvocationID') or unit['InvocationID'] == OLD_INVOCATION, 'old unit identity changed'
    assert not snapshot['processes'] and not snapshot['cgroup_pids'], 'old task remains alive'
    assert not snapshot['listeners'], 'old or continuation transport port still occupied'
    assert snapshot['host_available'] >= 32 * GIB and snapshot['disk_free'] >= 32 * GIB
    last = snapshot['last_resource']
    assert last and last['swap'] == 0 and last['available'] >= 32 * GIB
    assert last['disk_free'] >= 32 * GIB, 'last original resource sample violated a nondeadline guard'
    assert snapshot['gate']['status'] == 'passed'
    assert snapshot['build']['experiment'] == BINARY_SHA
    assert snapshot['validator_sha256'] == VALIDATOR_SHA
    jobs = snapshot['jobs']
    assert len(jobs) == 14 and len({j['name'] for j in jobs}) == 14
    deadline_evidence = []
    guard = snapshot.get('guard_failure')
    if guard and 'deadline/host-available/swap/disk guard: ' in guard.get('error', ''):
        raw = guard['error'].rsplit('deadline/host-available/swap/disk guard: ', 1)[1].splitlines()[0]
        row = json.loads(raw)
        assert row['at'] >= OLD_END and row['available'] >= 32 * GIB
        assert row['disk_free'] >= 32 * GIB and row['swap'] == 0, 'nondeadline guard failure'
        deadline_evidence.append('recorded deadline guard with healthy host resources and zero swap')
    for row in snapshot.get('journal', []):
        message = str(row.get('MESSAGE', ''))
        at = int(row.get('__REALTIME_TIMESTAMP') or 0) / 1e6
        belongs = (row.get('UNIT') == OLD_UNIT or row.get('_SYSTEMD_UNIT') == OLD_UNIT)
        if belongs and at >= OLD_END - 2 and 'Service reached runtime time limit' in message:
            keys = ['INVOCATION_ID']
            if row.get('_SYSTEMD_UNIT') == OLD_UNIT:
                keys.append('_SYSTEMD_INVOCATION_ID')
            for key in keys:
                assert not row.get(key) or row[key] == OLD_INVOCATION, 'unrelated journal invocation'
            deadline_evidence.append('systemd runtime limit journal event')
    assert deadline_evidence, 'no explicit original-deadline evidence; diagnose before any retry'
    for key in ('failure', 'guard_failure'):
        value = snapshot.get(key)
        if value:
            assert value['at'] >= OLD_END - 2, 'earlier nondeadline failure: ' + key
    completed = []
    remaining = []
    for job in jobs:
        case = snapshot['cases'][job['name']]
        result = case.get('result')
        if result and result.get('status') == 'validated':
            assert result['job'] == job and result['simulator_returncode'] == 0
            assert case['producer']['status'] == 'complete'
            completed.append(job['name'])
        else:
            if result:
                assert result['job'] == job and result['ended_utc'] >= OLD_END - 2
                assert 'feed/guard failed' in result.get('error', ''), 'nondeadline case failure requires diagnosis'
            if case['exists']:
                active = snapshot['active'] or {}
                assert job['name'] in (active.get('job'), active.get('last_job')), 'unexplained partial'
            remaining.append(job)
    reported = (snapshot.get('completed') or {}).get('jobs', [])
    assert set(reported) <= set(completed), 'completed receipt/result disagreement'
    assert remaining, 'all fourteen already validated; continuation prohibited'
    return dict(completed=completed, remaining=remaining, deadline_evidence=deadline_evidence)


def windows_snapshot():
    script = r'''$rows=@(Get-CimInstance Win32_Process | Where-Object {
      $_.Name -match '^(python|pythonw|ssh)\.exe$' -and
      ($_.CommandLine -match 'qwen32b-replay[/\\](send|wait_service|audit_completed)\.py|127\.0\.0\.1:17736')
    } | ForEach-Object { $p=Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue
      if ($p) { [ordered]@{pid=$_.ProcessId;parent=$_.ParentProcessId;command=$_.CommandLine;
        creation_ticks=$_.CreationDate.ToUniversalTime().Ticks.ToString();
        start_ticks=$p.StartTime.ToUniversalTime().Ticks.ToString();affinity=$p.ProcessorAffinity.ToInt64()} }
    }); ConvertTo-Json -InputObject $rows -Depth 5 -Compress'''
    rows = json.loads(subprocess.check_output(['powershell', '-NoProfile', '-Command', script],
                                             text=True, creationflags=subprocess.CREATE_NO_WINDOW))
    return dict(at=time.time(), old_processes=rows)


def local_admit(out):
    assert OLD_END <= time.time() < END
    out = pathlib.Path(out)
    for name in ('sender.once', 'sender-failure.json', 'waiter-failure.json', 'result.json'):
        assert not (out / name).exists(), 'new continuation already attempted: ' + name
    current = windows_snapshot()
    assert not current['old_processes'], 'old Windows sender or SSH still alive'
    manifest = read_small(pathlib.Path(out) / 'continuation.json')
    assert manifest['deadline'] == END and manifest['original_deadline'] == OLD_END
    assert manifest['server_root'] == NEW_ROOT and manifest['unit'] == NEW_UNIT
    assert small_sha(pathlib.Path(out) / 'settings.json') == manifest['settings_sha256']
    jobs = read_small(pathlib.Path(out) / 'jobs.json')
    assert jobs == manifest['remaining'], 'continuation job subset changed'
    assert small_sha(pathlib.Path(out) / 'jobs.json') == manifest['jobs_sha256']
    for name, digest in manifest['runtime_sha256'].items():
        assert small_sha(out / name) == digest, 'continuation runtime changed: ' + name


def server_admit(root):
    root = pathlib.Path(root)
    assert str(root) == NEW_ROOT
    for name in ('controller.once', 'failure.json', 'guard-failure.json', 'result.json'):
        assert not (root / name).exists(), 'new continuation already attempted: ' + name
    snapshot = server_snapshot()
    selected = select_remaining(snapshot)
    manifest = read_small(root / 'continuation.json')
    assert manifest['deadline'] == END and manifest['original_deadline'] == OLD_END
    assert manifest['unit'] == NEW_UNIT and manifest['server_root'] == NEW_ROOT
    assert selected['remaining'] == manifest['remaining'] == read_small(root / 'jobs.json')
    assert selected['completed'] == manifest['completed']
    assert small_sha(root / 'settings.json') == manifest['settings_sha256'] == snapshot['settings_sha256']
    assert small_sha(root / 'jobs.json') == manifest['jobs_sha256']
    assert small_sha(root / 'gate-verification.json') == manifest['gate_sha256'] == snapshot['gate_sha256']
    assert small_sha(root / 'validate_case.py') == VALIDATOR_SHA
    for name, digest in manifest['runtime_sha256'].items():
        assert small_sha(root / name) == digest, 'continuation runtime changed: ' + name


if __name__ == '__main__':
    print(json.dumps(server_snapshot()))
