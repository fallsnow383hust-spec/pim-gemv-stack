"""Prepare the last authorized baseline in a new root; never starts a process."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

import finalcase_contract as contract

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).resolve().parent
OLD_OUT = ROOT / 'reports' / contract.OLD_REPORT
OUT = ROOT / 'reports' / contract.REPORT_NAME
SSH = ['ssh', '-T', '-i', 'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server',
       '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', 'pim-server']
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def render():
    frozen = contract.read_small(OLD_OUT / 'AUTHORIZATION.json')['runtime_sha256']
    outputs = {}
    for name in ('controller.py', 'send.py', 'start_service.py', 'wait_service.py'):
        data = (OLD_OUT / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == frozen[name]
        text = data.decode().replace('\r\n', '\n')
        changes = [(contract.OLD_ROOT, contract.NEW_ROOT),
                   ('pim-qwen32b-replay-cont1-20261104.service', contract.NEW_UNIT),
                   (contract.OLD_REPORT, contract.REPORT_NAME),
                   ('1793797200', str(contract.END)), ('17737', str(contract.PORT)),
                   ('2026-11-04 13:00:00 UTC', '2026-11-04 15:26:00 UTC')]
        for old, new in changes:
            text = text.replace(old, new)
        compile(text, name, 'exec')
        outputs[name] = text.encode()
    outputs['continuation_contract.py'] = (SOURCE / 'finalcase_contract.py').read_bytes()
    outputs['prior_contract.py'] = (OLD_OUT / 'continuation_contract.py').read_bytes()
    assert hashlib.sha256(outputs['prior_contract.py']).hexdigest() == contract.PRIOR_SHA
    assert b'transport-gate' not in outputs['controller.py']
    for name, value in outputs.items():
        compile(value, name, 'exec')
    return outputs


def server_probe():
    code = (SOURCE / 'finalcase_contract.py').read_text('utf-8')
    script = ('scope={"__name__":"read_only_probe", "__file__":' + repr(contract.OLD_ROOT + '/readonly-probe.py') +
              '};exec(compile(' + repr(code) + ',"finalcase_contract.py","exec"),scope);'
              'print(scope["json"].dumps(scope["server_snapshot"]()))')
    start = time.monotonic()
    r = subprocess.run(SSH + ['python3 -B -'], input=script.encode(),
                       capture_output=True, timeout=40, creationflags=NO_WINDOW)
    assert r.returncode == 0, r.stderr.decode(errors='replace')[-2000:]
    assert time.monotonic() - start < 40
    return json.loads(r.stdout), time.time()


def prepare():
    assert contract.START <= time.time() < contract.END
    assert not OUT.exists(), 'already prepared; inspect, do not repeat'
    windows = contract.windows_snapshot()
    assert not windows['processes'], windows
    snapshot, received = server_probe()
    selected = contract.select_remaining(snapshot, observed_at=received)
    original = ROOT / 'reports/qwen32b-replay-20261104'
    assert snapshot['original']['jobs'] == contract.read_small(original / 'jobs.json')
    assert snapshot['continuation']['jobs'] == contract.read_small(OLD_OUT / 'jobs.json')
    assert snapshot['continuation']['settings_sha256'] == contract.small_sha(OLD_OUT / 'settings.json')
    accepted = {}
    for name in selected['completed']:
        previous = original if name in contract.prior('original')['select_remaining'](
            snapshot['original'], observed_at=received)['completed'] else OLD_OUT
        audit = previous / 'accepted' / name / 'independent-audit.json'
        assert contract.read_small(audit)['status'] == 'passed', name
        accepted[name] = dict(path=str(audit), sha256=contract.small_sha(audit))
    scripts = render()
    settings = (OLD_OUT / 'settings.json').read_bytes()
    jobs = (json.dumps(selected['remaining'], indent=2) + '\n').encode()
    manifest = dict(user_instruction='继续实验', instruction_observed_utc='2026-11-04T13:26:00Z',
        original_deadline=contract.OLD_END, deadline=contract.END,
        deadline_basis='agent-selected two-hour protective window for this one-case continuation; not a user-quoted duration',
        server_root=contract.NEW_ROOT, unit=contract.NEW_UNIT,
        completed=selected['completed'], remaining=selected['remaining'], accepted_preserved=accepted,
        settings_sha256=hashlib.sha256(settings).hexdigest(), jobs_sha256=hashlib.sha256(jobs).hexdigest(),
        gate_sha256=snapshot['continuation']['gate_sha256'],
        runtime_sha256={n: hashlib.sha256(b).hexdigest() for n, b in scripts.items()},
        preparation_utc=time.time(), prior_snapshot=snapshot, windows_exit=windows,
        deadline_evidence=selected['deadline_evidence'])
    OUT.mkdir()
    contract.save(OUT / 'continuation.json', manifest)
    for name, data in {**scripts, 'settings.json': settings, 'jobs.json': jobs}.items():
        (OUT / name).write_bytes(data)
    (OUT / '.gitignore').write_text('replay-session.key\n*.zip\nwalk-events.bin\n', encoding='utf-8')
    (OUT / '.gitattributes').write_text('* -text\n', encoding='utf-8')
    names = [*scripts, 'settings.json', 'jobs.json', 'continuation.json']
    payload = dict(files={n: base64.b64encode((OUT / n).read_bytes()).decode() for n in names})
    remote = r'''
import base64,hashlib,json,os,pathlib,shutil,sys,time
p=json.load(sys.stdin);root=pathlib.Path(%r);old=pathlib.Path(%r)
assert %r <= time.time() < %r and not root.exists()
files={n:base64.b64decode(b) for n,b in p['files'].items()}
assert all('/' not in n and '\\' not in n and len(b)<8*1024*1024 for n,b in files.items())
scope={'__name__':'admission','__file__':str(old/'readonly-probe.py')}
exec(compile(files['continuation_contract.py'],'continuation_contract.py','exec'),scope)
now=scope['server_snapshot']();chosen=scope['select_remaining'](now)
m=json.loads(files['continuation.json']);assert chosen['remaining']==m['remaining'] and chosen['completed']==m['completed']
assert now['continuation']['settings_sha256']==m['settings_sha256']
assert now['continuation']['gate_sha256']==m['gate_sha256']
unit=scope['prior']('original')['_unit_state'](m['unit'])
assert unit.get('LoadState')=='not-found' and int(unit.get('MainPID','-1'))==0
root.mkdir(mode=0o700)
for n,b in files.items(): (root/n).write_bytes(b)
for n in ['gate-verification.json','build.json','validate_case.py']:
 assert (old/n).stat().st_size<8*1024*1024;shutil.copyfile(old/n,root/n)
assert (old/'experiment').stat().st_size<32*1024*1024
shutil.copyfile(old/'experiment',root/'experiment')
assert hashlib.sha256((root/'experiment').read_bytes()).hexdigest()==%r
key=os.urandom(32)
with os.fdopen(os.open(root/'replay-session.key',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(key)
scope['__file__']=str(root/'continuation_contract.py');scope['server_admit'](root)
receipt={'status':'prepared_not_started','root':str(root),'at':time.time(),
 'small_sha256':{n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in [*files,'gate-verification.json','build.json','validate_case.py']}}
(root/'deployment-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps({'receipt':receipt,'private_session_material':base64.b64encode(key).decode()}))
''' % (contract.NEW_ROOT, contract.OLD_ROOT, contract.START, contract.END, contract.BINARY_SHA)
    r = subprocess.run(SSH + ['python3 -B -c ' + shlex.quote(remote)], input=json.dumps(payload).encode(),
                       capture_output=True, timeout=50, creationflags=NO_WINDOW)
    # May contain fresh private session material. Never log stdout, even on error.
    assert r.returncode == 0, r.stderr.decode(errors='replace')[-2000:]
    response = json.loads(r.stdout)
    private = base64.b64decode(response.pop('private_session_material'))
    assert len(private) == 32
    with (OUT / 'replay-session.key').open('xb') as f:
        f.write(private)
    contract.save(OUT / 'deployment-receipt.json', response['receipt'])
    cmd = ('@echo off\r\nssh -tt -i C:/Users/feiya/.ssh/id_ed25519_codex_pim_server '
           '-o ServerAliveInterval=15 pim-server python3 -B ' + contract.NEW_ROOT + '/start_service.py\r\npause\r\n')
    (OUT / 'start-finalcase.cmd').write_bytes(cmd.encode())
    (OUT / 'launch-evidence').mkdir()
    (OUT / 'launch-evidence/build.json').write_bytes((OLD_OUT / 'launch-evidence/build.json').read_bytes())
    (OUT / 'layout-acceptance.json').write_bytes((OLD_OUT / 'layout-acceptance.json').read_bytes())
    print(json.dumps(dict(status='prepared_not_started', remaining=[contract.TARGET], output=str(OUT))))


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-check']:
        print(json.dumps({'status': 'render_only', 'sha256': {n: hashlib.sha256(b).hexdigest() for n,b in render().items()}}))
    elif sys.argv[1:] == ['--probe']:
        s, received = server_probe()
        destination = ROOT / '.tmp/finalcase-prior-snapshot.json'
        contract.save(destination, dict(snapshot=s, received_at=received, windows=contract.windows_snapshot()))
        print(json.dumps(contract.select_remaining(s, observed_at=received)))
    else:
        assert not sys.argv[1:]
        prepare()
