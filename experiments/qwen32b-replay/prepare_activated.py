"""Prepare and independently verify one new authenticated-start session, without starting it."""
import base64,hashlib,json,os,shlex,subprocess,sys,time
from pathlib import Path
import activation_contract as c

ROOT=Path(__file__).resolve().parents[2];SRC=Path(__file__).parent
OLD=ROOT/'reports/qwen32b-replay-finalcase-20261104'; OUT=ROOT/'reports'/c.REPORT
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','pim-server']
def digest(b):return hashlib.sha256(b).hexdigest()
def cli(code):
    p=subprocess.run(SSH+['python3 -B -'],input=code.encode(),capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)
    assert p.returncode==0,p.stderr.decode(errors='replace')[-1700:]
    return json.loads(p.stdout)
def exact(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b)
def render():
    frozen=c.read(OLD/'AUTHORIZATION.json')['runtime_sha256']; rendered={}
    for n in ['controller.py','send.py','start_service.py']:
        assert c.sha(OLD/n)==frozen[n]
        s=(OLD/n).read_text('utf-8').replace(c.OLD,c.SERVER).replace('pim-qwen32b-replay-cont2-20261104.service',c.UNIT).replace('qwen32b-replay-finalcase-20261104',c.REPORT).replace('17738',str(c.PORT))
        if n=='controller.py':
            s=exact(s,'END=1793805960.0 # Authorized fixed final deadline: 2026-11-04 15:26:00 UTC','END=0.0\nEND_MONOTONIC=0.0  # set only in the actual service')
            s=exact(s,'    from continuation_contract import server_admit\n    server_admit(ROOT)','    global END,END_MONOTONIC\n    from continuation_contract import activate\n    window=activate(ROOT);END=window["deadline_utc"];END_MONOTONIC=window["deadline_monotonic"]')
            s=exact(s,'if time.time()>=END or available','if time.monotonic()>=END_MONOTONIC or available')
        elif n=='send.py':
            s=exact(s,'END=1793805960.0','END=0.0 # loaded from the authenticated service receipt')
            s=exact(s,'    from continuation_contract import local_admit\n    local_admit(OUT)','    global END\n    from continuation_contract import sender_deadline\n    END=sender_deadline(OUT)')
        else:
            s=exact(s,'END=1793805960','from continuation_contract import SPAN')
            s=exact(s,'assert time.time()<END and not (ROOT/', 'assert not (ROOT/')
            s=exact(s,'str(int(END-time.time()))','str(SPAN)')
        assert '1793805960' not in s and 'transport-gate' not in s
        rendered[n]=s.encode()
    rendered['continuation_contract.py']=(SRC/'activation_contract.py').read_bytes()
    rendered['auth_entry.py']=(SRC/'activation_entry.py').read_bytes()
    for n,b in rendered.items():compile(b,n,'exec')
    return rendered

def prepare():
    assert not OUT.exists(),'new local root already exists; inspect it'
    small=render()
    # The user approved this one interactive entry; computation remains off here.
    from importlib.util import spec_from_file_location,module_from_spec
    # Get the exact admission inventory without importing a deployed sender.
    import types
    mod=types.ModuleType('local_admission')
    src=small['auth_entry.py'].decode()
    source=src[:src.index('def observe():')].replace('from continuation_contract import PORT,SERVER,UNIT,manifest,once,read','from activation_contract import PORT,SERVER,UNIT,manifest,once,read')
    mod.__file__=str(OUT/'auth_entry.py');exec(compile(source,mod.__file__,'exec'),mod.__dict__)
    mod.pin();win=mod.windows_rows();assert not win,win
    receipt=c.read(OLD/'after-deadline-verification-20261105.json')
    assert receipt['accepted']==13 and receipt['server_once_and_run_directory_absent']
    code="scope={'__name__':'admit'};exec("+repr(small['continuation_contract.py'].decode())+",scope);u=scope['unit_state'](scope['UNIT']);assert u['LoadState']=='not-found' and u['MainPID']=='0';assert not scope['Path'](scope['SERVER']).exists();print(scope['json'].dumps(scope['history']()))"
    history=cli(code);m0=c.read(OLD/'continuation.json')
    assert history['remaining']==m0['remaining'] and history['completed']==m0['completed']
    for n,d in m0['accepted_preserved'].items():
        assert c.sha(d['path'])==d['sha256'] and c.read(d['path'])['status']=='passed',n
    assert c.sha(OLD/'settings.json')==c.SETTINGS and c.sha(OLD/'jobs.json')==m0['jobs_sha256']
    local_walkers={}
    for report in ['qwen32b-replay-20261104','qwen32b-replay-continuation-20261104','qwen32b-replay-finalcase-20261104']:
        folder=ROOT/'reports'/report
        for j in c.read(folder/'jobs.json'):
            f=folder/'accepted'/j['name']/'walk-events.bin'
            if f.exists():local_walkers[str(f)]=f.stat().st_size
    base_bytes=6573679297
    assert any(v==15867904 and '/qwen32b-replay-20261104-v1/runs/layer-011-warm4/' in k for k,v in history['old_walkers'].items())
    total=base_bytes+sum(local_walkers.values())+sum(history['old_walkers'].values())+(512<<20)
    assert total<8*c.GIB
    m=dict(authorization='现在安排，认证后计时',server_root=c.SERVER,unit=c.UNIT,span_seconds=c.SPAN,deadline_anchor='actual_protected_service_start',
           completed=history['completed'],remaining=history['remaining'],jobs_sha256=m0['jobs_sha256'],settings_sha256=c.SETTINGS,
           gate_sha256=m0['gate_sha256'],runtime_sha256={n:digest(v) for n,v in small.items()},prepared_utc=time.time(),deadline_utc=None)
    OUT.mkdir()
    (OUT/'.gitignore').write_text('replay-session.key\nwalk-events.bin\n*.zip\n',encoding='utf-8')
    (OUT/'.gitattributes').write_text('* -text\n',encoding='utf-8')
    c.once(OUT/'continuation.json',m)
    files={**small,'settings.json':(OLD/'settings.json').read_bytes(),'jobs.json':(OLD/'jobs.json').read_bytes(),'continuation.json':(OUT/'continuation.json').read_bytes()}
    for n,b in files.items():
        if n!='continuation.json': (OUT/n).write_bytes(b)
    c.once(OUT/'prior-admission.json',dict(checked_utc=time.time(),windows_replay_processes=win,server=history,base_input_charge=base_bytes,
           local_old_walker_bytes=local_walkers,new_both_ends_allowance=256<<20,reserve=256<<20,total_bytes=total))
    remote=r'''
import base64,hashlib,json,os,pathlib,shutil,sys,time
files={n:base64.b64decode(v) for n,v in json.load(sys.stdin).items()}
assert all('/' not in n and '\\' not in n and len(b)<8*1024**2 for n,b in files.items())
scope={'__name__':'prepare'};exec(compile(files['continuation_contract.py'],'continuation_contract.py','exec'),scope)
root=pathlib.Path(scope['SERVER']);old=pathlib.Path(scope['OLD']);assert not root.exists()
u=scope['unit_state'](scope['UNIT']);assert u['LoadState']=='not-found' and u['MainPID']=='0'
h=scope['history']();m=json.loads(files['continuation.json']);assert h['completed']==m['completed'] and h['remaining']==m['remaining']
root.mkdir(mode=0o700)
for n,b in files.items():(root/n).write_bytes(b)
for n in ['gate-verification.json','build.json','validate_case.py','experiment']:
 assert (old/n).stat().st_size < (32 if n=='experiment' else 8)*1024**2;shutil.copyfile(old/n,root/n)
assert scope['sha'](root/'experiment',32<<20)==scope['BIN'];scope['server_admit'](root)
key=os.urandom(32)
with os.fdopen(os.open(root/'replay-session.key',os.O_EXCL|os.O_CREAT|os.O_WRONLY,0o600),'wb') as f:f.write(key)
receipt=dict(status='prepared_no_service_or_clock',at=time.time(),sha256={n:scope['sha'](root/n) for n in [*files,'gate-verification.json','build.json','validate_case.py']})
scope['once'](root/'deployment-receipt.json',receipt)
print(json.dumps(dict(receipt=receipt,private_material=base64.b64encode(key).decode())))
'''
    response=subprocess.run(SSH+['python3 -B -c '+shlex.quote(remote)],input=json.dumps({n:base64.b64encode(v).decode() for n,v in files.items()}).encode(),capture_output=True,timeout=50,creationflags=subprocess.CREATE_NO_WINDOW)
    # Remote stdout includes newly generated session material. Never log it.
    assert response.returncode==0,response.stderr.decode(errors='replace')[-1700:]
    d=json.loads(response.stdout);key=base64.b64decode(d.pop('private_material'));assert len(key)==32
    with (OUT/'replay-session.key').open('xb') as f:f.write(key)
    c.once(OUT/'deployment-receipt.json',d['receipt'])
    names=list(d['receipt']['sha256'])
    check=cli("import sys,json;from pathlib import Path;root=Path(%r);sys.path.insert(0,str(root));import continuation_contract as c;print(json.dumps(dict(sha256={n:c.sha(root/n) for n in %r},binary=c.sha(root/'experiment',32<<20),unit=c.unit_state(c.UNIT),window_exists=(root/'activation-window.json').exists(),once=(root/'controller.once').exists())))"%(c.SERVER,names))
    assert check['sha256']==d['receipt']['sha256'] and check['binary']==c.BIN
    assert all(check['sha256'][n]==digest(b) for n,b in files.items())
    old_deploy=c.read(OLD/'deployment-receipt.json')['small_sha256']
    assert all(check['sha256'][n]==old_deploy[n] for n in ['gate-verification.json','build.json','validate_case.py'])
    assert check['unit']['LoadState']=='not-found' and not check['window_exists'] and not check['once']
    c.once(OUT/'deployment-independent-check.json',dict(status='passed',actual=check,files=len(names)))
    (OUT/'layout-acceptance.json').write_bytes((OLD/'layout-acceptance.json').read_bytes())
    (OUT/'launch-evidence').mkdir();(OUT/'launch-evidence/build.json').write_bytes((OLD/'launch-evidence/build.json').read_bytes())
    cmd='@echo off\r\nchcp 65001 >nul\r\ntitle 32B head_tail-warm4 - server authentication\r\n"'+sys.executable+'" -B -X utf8 "'+str(OUT/'auth_entry.py')+'"\r\npause\r\n'
    (OUT/'start-authorized-finalcase.cmd').write_bytes(cmd.encode('utf-8'))
    print(json.dumps(dict(status='prepared_no_clock_yet',case=c.TARGET,verified_small_files=len(names),budget=total,entry=str(OUT/'start-authorized-finalcase.cmd'))))

if __name__=='__main__':
    if sys.argv[1:]==['--check']:
        b=render()
        # Everything that replays data or counts performance is byte-identical
        # to the frozen code after reversing namespace substitutions.
        old=(OLD/'controller.py').read_text('utf-8')
        new=b['controller.py'].decode()
        assert old[old.index('def run_job'):old.index('def main()')]==new[new.index('def run_job'):new.index('def main()')]
        old=(OLD/'send.py').read_text('utf-8')
        new=b['send.py'].decode().replace(str(c.PORT),'17738')
        assert old[old.index('def check_parts'):old.index('def main()')]==new[new.index('def check_parts'):new.index('def main()')]
        x=c.window_from_start(20_000_000,21.5,1000)
        assert x['start_utc']==998.5 and x['deadline_utc']==8198.5 and x['deadline_monotonic']==7220
        for start,mono in [(0,100),(20_000_000,19),(20_000_000,7220)]:
            try:c.window_from_start(start,mono,1000)
            except AssertionError:pass
            else:raise AssertionError('invalid service time admitted')
        assert b"'--property=RuntimeMaxSec='+str(SPAN)" in b['start_service.py']
        print('PASS: frozen replay/feed/validation bodies; service anchor, expired/future/absent starts and systemd cap')
    else:
        assert not sys.argv[1:]; prepare()
