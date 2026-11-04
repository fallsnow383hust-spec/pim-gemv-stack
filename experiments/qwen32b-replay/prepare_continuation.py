"""Prepare the authorized continuation after the original hard stop. Never starts it.

--self-check renders and validates code locally without SSH, inputs, or a new run.
Default execution is refused before 17:32 Beijing or without deadline/exit evidence.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

import continuation_contract as contract

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).resolve().parent
OLD_OUT = ROOT / 'reports/qwen32b-replay-20261104'
OUT = ROOT / 'reports' / contract.REPORT_NAME
SSH = ['ssh', '-T', '-i', 'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server',
       '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', 'pim-server']


def replace_exact(text, old, new, count=1):
    assert text.count(old) == count, ('source preimage count changed', old, text.count(old))
    return text.replace(old, new)


def render():
    hashes = contract.read_small(OLD_OUT / 'source-sha256.json')
    outputs = {}
    for name in ('controller.py', 'send.py', 'start_service.py', 'wait_service.py'):
        data = (SOURCE / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == hashes['experiments/qwen32b-replay/' + name]
        text = data.decode().replace('\r\n', '\n')
        text = text.replace(contract.OLD_UNIT, contract.NEW_UNIT)
        text = text.replace(contract.OLD_ROOT, contract.NEW_ROOT)
        text = text.replace('1793784720', '1793797200')
        text = text.replace('17736', '17737')
        if name in ('controller.py', 'start_service.py'):
            text = replace_exact(text, 'def main():\n',
                                 'def main():\n    from continuation_contract import server_admit\n'
                                 '    server_admit(ROOT)\n')
        if name == 'controller.py':
            text = text.replace('# 2026-11-04 09:32:00 UTC; never reset',
                                '# Authorized fixed final deadline: 2026-11-04 13:00:00 UTC')
            start = text.index("                if req.get('job')=='transport-gate':")
            end = text.index("                name=req['job'];", start)
            text = text[:start] + text[end:]  # Historical gate is reused, never rerun.
        elif name == 'send.py':
            text = replace_exact(text, "OUT=ROOT/'reports/qwen32b-replay-20261104'",
                                 "OUT=ROOT/'reports/" + contract.REPORT_NAME + "'")
            text = replace_exact(text, 'def main():\n',
                                 'def main():\n    from continuation_contract import local_admit\n'
                                 '    local_admit(OUT)\n')
            text = text.replace("'original deadline'", "'authorized final deadline'")
        elif name == 'wait_service.py':
            text = replace_exact(text, 'def main():\n',
                                 'def main():\n    from continuation_contract import local_admit\n'
                                 '    local_admit(OUT)\n'
                                 "    with (OUT/'waiter.once').open('x') as marker:marker.write(str(time.time()))\n")
            start = text.index("    token=(OUT/'replay-session.key').read_bytes().hex()")
            end = text.index("    with (OUT/'sender.stdout.log').open('xb')", start)
            text = text[:start] + text[end:]
            text = text.replace('original deadline while waiting', 'authorized final deadline while waiting')
        compile(text, name, 'exec')
        outputs[name] = text.encode()
    outputs['continuation_contract.py'] = (SOURCE / 'continuation_contract.py').read_bytes()
    assert b'transport-gate' not in outputs['controller.py']
    assert b"job='transport-gate'" not in outputs['wait_service.py']
    for name in outputs:
        compile(outputs[name], name, 'exec')
    return outputs


def server_probe():
    code = (SOURCE / 'continuation_contract.py').read_bytes()
    before = time.time()
    started = time.monotonic()
    result = subprocess.run(SSH + ['python3', '-B', '-'], input=code, capture_output=True,
                            timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    received = time.time()
    elapsed = time.monotonic() - started
    assert result.returncode == 0, result.stderr.decode(errors='replace')[-2000:]
    assert 0 <= elapsed <= 30 and 0 <= received - before <= 30, 'invalid live probe interval'
    snapshot = json.loads(result.stdout)
    snapshot['local_probe'] = dict(started_at=before, received_at=received,
                                   elapsed_monotonic_seconds=elapsed,
                                   local_minus_server_at_receive=received-snapshot['at'])
    return snapshot


def prepare():
    assert contract.OLD_END <= time.time() < contract.END, 'prepare only after original deadline'
    assert not OUT.exists(), 'continuation directory already exists; inspect, never rerun prepare'
    windows = contract.windows_snapshot()
    assert not windows['old_processes'], windows
    snapshot = server_probe()
    selected = contract.select_remaining(snapshot, observed_at=snapshot['local_probe']['received_at'])
    assert snapshot['jobs'] == contract.read_small(OLD_OUT / 'jobs.json')
    assert snapshot['settings_sha256'] == contract.small_sha(OLD_OUT / 'settings.json')
    assert snapshot['gate_sha256'] == contract.read_small(OLD_OUT / 'gate-evidence-sha256.json')['gate-verification.json']
    for name in selected['completed']:
        audit = contract.read_small(OLD_OUT / 'accepted' / name / 'independent-audit.json')
        assert audit and audit['status'] == 'passed', 'collect/audit newly validated original case first: ' + name
    scripts = render()
    settings = (OLD_OUT / 'settings.json').read_bytes()
    jobs = (json.dumps(selected['remaining'], indent=2) + '\n').encode()
    manifest = dict(original_deadline=contract.OLD_END, deadline=contract.END,
                    server_root=contract.NEW_ROOT, unit=contract.NEW_UNIT,
                    completed=selected['completed'], remaining=selected['remaining'],
                    settings_sha256=hashlib.sha256(settings).hexdigest(),
                    jobs_sha256=hashlib.sha256(jobs).hexdigest(), gate_sha256=snapshot['gate_sha256'],
                    runtime_sha256={n: hashlib.sha256(b).hexdigest() for n, b in scripts.items()},
                    preparation_utc=time.time(), original_snapshot=snapshot,
                    windows_exit=windows, deadline_evidence=selected['deadline_evidence'])
    OUT.mkdir()
    contract.save(OUT / 'continuation.json', manifest)
    for name, data in {**scripts, 'settings.json': settings, 'jobs.json': jobs}.items():
        (OUT / name).write_bytes(data)
    (OUT / '.gitignore').write_text('replay-session.key\n*.zip\nwalk-events.bin\n', encoding='utf-8')
    (OUT / '.gitattributes').write_text('* -text\n', encoding='utf-8')
    payload = dict(files={n: base64.b64encode((OUT / n).read_bytes()).decode() for n in
                         [*scripts, 'settings.json', 'jobs.json', 'continuation.json']})
    remote = r'''
import base64,hashlib,json,os,pathlib,shutil,sys,time
p=json.load(sys.stdin);root=pathlib.Path(%r);old=pathlib.Path(%r)
assert %r <= time.time() < %r and not root.exists()
files={n:base64.b64decode(b) for n,b in p['files'].items()}
assert all('/' not in n and '\\' not in n and len(b)<8*1024*1024 for n,b in files.items())
scope={'__name__':'contract_admission'};exec(compile(files['continuation_contract.py'],'continuation_contract.py','exec'),scope)
now=scope['server_snapshot']();chosen=scope['select_remaining'](now)
m=json.loads(files['continuation.json']);assert chosen['remaining']==m['remaining'] and chosen['completed']==m['completed']
assert now['settings_sha256']==m['settings_sha256'] and now['gate_sha256']==m['gate_sha256']
root.mkdir(mode=0o700)
for n,b in files.items(): (root/n).write_bytes(b)
for n in ['gate-verification.json','build.json','validate_case.py']:
 assert (old/n).stat().st_size<8*1024*1024;shutil.copyfile(old/n,root/n)
assert (old/'experiment').stat().st_size<32*1024*1024
shutil.copyfile(old/'experiment',root/'experiment')
assert hashlib.sha256((root/'experiment').read_bytes()).hexdigest()==%r
key=os.urandom(32)
with os.fdopen(os.open(root/'replay-session.key',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(key)
scope['server_admit'](root)
receipt={'status':'prepared_not_started','root':str(root),'at':time.time(),
         'small_sha256':{n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in [*files,'gate-verification.json','build.json','validate_case.py']}}
(root/'deployment-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps({'receipt':receipt,'private_session_material':base64.b64encode(key).decode()}))
''' % (contract.NEW_ROOT, contract.OLD_ROOT, contract.OLD_END, contract.END, contract.BINARY_SHA)
    result = subprocess.run(SSH + ['python3 -B -c ' + shlex.quote(remote)],
                            input=json.dumps(payload).encode(), capture_output=True, timeout=45,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    # stdout can contain fresh private session material: never print it, even on failure.
    assert result.returncode == 0, result.stderr.decode(errors='replace')[-2000:]
    response = json.loads(result.stdout)
    private = base64.b64decode(response.pop('private_session_material'))
    assert len(private) == 32
    with (OUT / 'replay-session.key').open('xb') as out:
        out.write(private)
    contract.save(OUT / 'deployment-receipt.json', response['receipt'])
    cmd = ('@echo off\r\nssh -tt -i C:/Users/feiya/.ssh/id_ed25519_codex_pim_server '
           '-o ServerAliveInterval=15 pim-server python3 -B ' + contract.NEW_ROOT + '/start_service.py\r\npause\r\n')
    (OUT / 'start-continuation.cmd').write_bytes(cmd.encode())
    print(json.dumps(dict(status='prepared_not_started',remaining=[j['name'] for j in selected['remaining']],
                          output=str(OUT),final_deadline_utc='2026-11-04T13:00:00Z')))


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-check']:
        rendered = render()
        print(json.dumps(dict(status='rendered_only_no_process_or_input_started',
                              sha256={n:hashlib.sha256(b).hexdigest() for n,b in rendered.items()})))
    else:
        assert not sys.argv[1:]
        prepare()
