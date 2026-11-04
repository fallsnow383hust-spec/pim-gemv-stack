"""Admission for the human-requested final case; old results remain immutable."""
import hashlib
import json
import os
import pathlib
import subprocess
import time

GIB = 1 << 30
OLD_END = 1793797200
# New instruction received/handled at 21:26 Beijing. Protective window, not a
# user-quoted duration; includes preparation, authentication, transfer and audit.
START = 1793798760
END = 1793805960
BASE = '/home/xfy/projects/pim-gemv-stack-stage512-20260927/'
ORIGINAL_ROOT = BASE + 'qwen32b-replay-20261104-v1'
OLD_ROOT = BASE + 'qwen32b-replay-20261104-cont1'
NEW_ROOT = BASE + 'qwen32b-replay-20261104-cont2'
NEW_UNIT = 'pim-qwen32b-replay-cont2-20261104.service'
REPORT_NAME = 'qwen32b-replay-finalcase-20261104'
OLD_REPORT = 'qwen32b-replay-continuation-20261104'
PORT = 17738
PRIOR_SHA = '0357cec25e2640173bbcb72a87a60213df065f13ae3ef8b0c6e75c863e4627ff'
BINARY_SHA = '081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3'
VALIDATOR_SHA = '233a12f9b460865460bedc55dffc343b2b0f4642f905ff30e89d76d0d16ba372'
TARGET = 'head_tail-warm4'


def read_small(path):
    path = pathlib.Path(path)
    if not path.exists():
        return None
    assert path.stat().st_size < 8 * 1024**2
    return json.loads(path.read_text('utf-8-sig'))


def small_sha(path):
    path = pathlib.Path(path)
    assert path.stat().st_size < 8 * 1024**2
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with pathlib.Path(path).open('x', encoding='utf-8') as f:
        json.dump(value, f, indent=2, ensure_ascii=False)
        f.write('\n')


def prior(which):
    path = pathlib.Path(__file__).with_name('prior_contract.py')
    if not path.exists():
        path = pathlib.Path(__file__).with_name('continuation_contract.py')
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == PRIOR_SHA
    # Reuse the already tested, read-only deadline/resource validator for each
    # historical run. Only the expected cardinality and namespace differ.
    source = data.decode().replace('== 14', '== EXPECTED_COUNT')
    scope = {'__name__': 'historical_contract', 'EXPECTED_COUNT': 14}
    exec(compile(source, str(path), 'exec'), scope)
    scope.update(END=END, PORT=PORT)
    if which == 'continuation':
        scope.update(EXPECTED_COUNT=5, OLD_ROOT=OLD_ROOT,
                     OLD_UNIT='pim-qwen32b-replay-cont1-20261104.service',
                     OLD_INVOCATION='17f95743b37749929bada41e121e999e',
                     OLD_END=OLD_END, OLD_PORT=17737)
    else:
        assert which == 'original'
    return scope


def server_snapshot():
    return {which: prior(which)['server_snapshot']()
            for which in ('original', 'continuation')}


def select_remaining(snapshot, now=None, observed_at=None):
    now = time.time() if now is None else now
    assert START <= now < END, 'outside the new final-case window'
    selected = {key: prior(key)['select_remaining'](
        snapshot[key], now=now, observed_at=observed_at) for key in snapshot}
    assert set(selected) == {'original', 'continuation'}
    first, second = selected['original'], selected['continuation']
    assert first['remaining'] == snapshot['continuation']['jobs'], 'historical subset changed'
    assert len(first['completed']) == 9 and len(second['completed']) == 4
    completed = first['completed'] + second['completed']
    assert len(set(completed)) == 13 and TARGET not in completed
    assert [j['name'] for j in second['remaining']] == [TARGET], 'only last case authorized'
    for key in ('settings_sha256', 'gate_sha256', 'validator_sha256'):
        assert snapshot['original'][key] == snapshot['continuation'][key]
    return dict(completed=completed, remaining=second['remaining'],
                deadline_evidence={k: v['deadline_evidence'] for k, v in selected.items()})


def windows_snapshot():
    script = r'''$rows=@(Get-CimInstance Win32_Process | Where-Object {
      $_.Name -match '^(python|pythonw|ssh)\.exe$' -and
      ($_.CommandLine -match 'qwen32b-replay[/\\](send|wait_service|audit_completed)\.py|qwen32b-replay-(continuation|finalcase)-20261104[/\\](send|wait_service)\.py|qwen32b-replay-20261104-(v1|cont1)/start_service\.py|127\.0\.0\.1:1773[678]')
    } | ForEach-Object { $p=Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue
      if ($p) { [ordered]@{pid=$_.ProcessId;parent=$_.ParentProcessId;command=$_.CommandLine;
        creation_ticks=$_.CreationDate.ToUniversalTime().Ticks.ToString();
        start_ticks=$p.StartTime.ToUniversalTime().Ticks.ToString();affinity=$p.ProcessorAffinity.ToInt64()} }
    }); ConvertTo-Json -InputObject $rows -Depth 5 -Compress'''
    rows = json.loads(subprocess.check_output(['powershell', '-NoProfile', '-Command', script],
                     text=True, creationflags=subprocess.CREATE_NO_WINDOW))
    return dict(at=time.time(), processes=rows)


def validate_manifest(root):
    m = read_small(root / 'continuation.json')
    assert m['deadline'] == END and m['original_deadline'] == OLD_END
    assert m['unit'] == NEW_UNIT and m['server_root'] == NEW_ROOT
    assert m['user_instruction'] == '继续实验'
    assert [j['name'] for j in m['remaining']] == [TARGET]
    assert len(set(m['completed'])) == 13 and TARGET not in m['completed']
    assert read_small(root / 'jobs.json') == m['remaining']
    for name in ('settings', 'jobs'):
        assert small_sha(root / (name + '.json')) == m[name + '_sha256']
    for name, digest in m['runtime_sha256'].items():
        assert small_sha(root / name) == digest, 'runtime changed: ' + name
    return m


def local_admit(out):
    import sys
    assert START <= time.time() < END
    out = pathlib.Path(out)
    validate_manifest(out)
    for name in ('sender.once', 'sender-failure.json', 'waiter-failure.json', 'result.json'):
        assert not (out / name).exists(), 'already attempted: ' + name
    role = pathlib.Path(sys.argv[0]).name
    if role == 'wait_service.py':
        assert not (out / 'waiter.once').exists(), 'waiter already attempted'
    for row in windows_snapshot()['processes']:
        if row['pid'] == os.getpid():
            continue
        # A sender may have exactly its already recorded, live parent waiter.
        saved = read_small(out / 'waiter-identity.json')
        assert role == 'send.py' and saved and row['pid'] == saved['pid']
        assert row['command'] == saved['command']
        assert row['creation_ticks'] == saved['creation_ticks']
        assert row['start_ticks'] == saved['start_ticks'] and row['affinity'] == 4


def server_admit(root):
    root = pathlib.Path(root)
    assert str(root) == NEW_ROOT
    for name in ('controller.once', 'failure.json', 'guard-failure.json', 'result.json'):
        assert not (root / name).exists(), 'already attempted: ' + name
    snapshot = server_snapshot()
    selected = select_remaining(snapshot)
    m = validate_manifest(root)
    assert selected['remaining'] == m['remaining'] and selected['completed'] == m['completed']
    assert m['settings_sha256'] == snapshot['continuation']['settings_sha256']
    assert small_sha(root / 'gate-verification.json') == m['gate_sha256'] == snapshot['continuation']['gate_sha256']
    assert small_sha(root / 'validate_case.py') == VALIDATOR_SHA


if __name__ == '__main__':
    print(json.dumps(server_snapshot()))
