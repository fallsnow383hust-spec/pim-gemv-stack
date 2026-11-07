"""Deploy reviewed small files into a fresh, inactive task namespace only."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
from common import *
from prepare import render, PROBE


def main():
    pin()
    assert not any((REPORT/n).exists() for n in ['deployment.json','replay-session.key','auth-entry.once','sender.once'])
    probe=remote(PROBE)
    save(REPORT/'predeployment-readiness.json',probe)
    assert probe['available']>=50*GIB and probe['disk_free']>=32*GIB
    old_budget=read(REPORT/'budget.json')
    assert probe['walkers']==old_budget['server_old_walkers']
    source=Path(__file__).resolve().parent
    # Preparation is still unstarted. Refresh reviewed orchestration changes;
    # the baseline, jobs, settings, normalizer and validator stay frozen.
    fresh=render()
    for name in ['common.py','transport.py','controller.py','start_service.py','send.py','collect.py','auth_entry.py']:
        fresh[name]=(source/name).read_bytes()
    for name,b in fresh.items():
        compile(b,name,'exec');(REPORT/name).write_bytes(b)
    manifest=read(REPORT/'manifest.json')
    manifest['files']={name:sha(REPORT/name) for name in manifest['files']}
    save(REPORT/'manifest.json',manifest)
    provenance={str(p.relative_to(REPO)).replace('\\','/'):sha(p) for p in [
        REPO/'experiments/qwen32b-replay/controller.py',REPO/'experiments/qwen32b-replay/gate.py',
        REPO/'experiments/qwen32b-replay/send.py',REPO/'experiments/qwen32b-replay/audit_completed.py',
        REPO/'experiments/stage541-layer-sampling/stream_native.py',REPO/'experiments/qwen32b-capture/receive_stream.py',
        REPO/'experiments/stage541-layer-sampling/validate_case.py',REPO/'experiments/qwen32b-replay-metrics/collect_metrics.py']}
    save(REPORT/'source-provenance.json',dict(sources=provenance,generated={n:sha(REPORT/n) for n in fresh},simulator_rebuilt=False))
    files={n:(REPORT/n).read_bytes() for n in [*manifest['files'],'manifest.json']}
    payload=json.dumps({n:base64.b64encode(b).decode() for n,b in files.items()}).encode()
    code=r'''
import base64,hashlib,json,os,shutil,sys,time
from pathlib import Path
os.sched_setaffinity(0,{2})
root=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-oracle-20261107-v1')
old=root.parent/'qwen32b-replay-20261104-v1'
assert not root.exists(),'existing namespace; do not overwrite'
files={n:base64.b64decode(b) for n,b in json.load(sys.stdin).items()}
assert all(Path(n).name==n and len(b)<8*1024**2 for n,b in files.items())
root.mkdir(mode=0o700)
for name,b in files.items():(root/name).write_bytes(b)
sys.path.insert(0,str(root));from common import verify_manifest,BIN,STOCK,sha,save,UNIT
from controller import unit
assert unit()['LoadState']=='not-found'
for name in ('experiment','stock','gate.jsonl.gz'):
 p=old/name;assert p.stat().st_size<32*1024**2
 shutil.copyfile(p,root/name)
assert sha(root/'experiment')==BIN and sha(root/'stock')==STOCK
gate=json.loads((root/'gate.json').read_text());assert sha(root/'gate.jsonl.gz')==gate['input_sha256']
settings=json.loads((root/'settings.json').read_text());assert sha(Path(settings['mmu']))==settings['mmu_sha256']
verify_manifest(root)
key=os.urandom(32)
with os.fdopen(os.open(root/'replay-session.key',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(key)
receipt=dict(status='deployed_not_started',at=time.time(),unit=unit(),sha256={n:sha(root/n) for n in files},binary=sha(root/'experiment'),stock=sha(root/'stock'),gate_input=sha(root/'gate.jsonl.gz'))
save(root/'deployment.json',receipt)
print(json.dumps({'receipt':receipt,'private_material':base64.b64encode(key).decode()}))
'''
    p=subprocess.run(SSH+['pim-server','python3 -B -c '+shlex.quote(code)],input=payload,capture_output=True,timeout=60,creationflags=HIDDEN)
    assert p.returncode==0,p.stderr.decode(errors='replace')[-2000:]
    response=json.loads(p.stdout)
    key=base64.b64decode(response.pop('private_material'));assert len(key)==32
    with (REPORT/'replay-session.key').open('xb') as f:f.write(key)
    save(REPORT/'deployment.json',response['receipt'])
    # Independent second SSH checks hashes and no activation, not just a copy receipt.
    check=remote("import json,sys;from pathlib import Path;root=Path(%r);sys.path.insert(0,str(root));from common import sha,verify_manifest;from controller import unit;verify_manifest(root);print(json.dumps({'sha256':{n:sha(root/n) for n in %r},'unit':unit(),'started':any((root/n).exists() for n in ['start.once','controller.once','activation-window.json','runs'])}))"%(SERVER,list(files)))
    assert check['sha256']==response['receipt']['sha256'] and not check['started'] and check['unit']['LoadState']=='not-found'
    assert all(check['sha256'][name]==hashlib.sha256(b).hexdigest() for name,b in files.items())
    save(REPORT/'deployment-independent.json',dict(status='passed',checked=check))
    cmd='@echo off\r\nchcp 65001 >nul\r\ntitle 32B six Oracle experiments - server authentication\r\n"'+sys.executable+'" -B -X utf8 "'+str(REPORT/'auth_entry.py')+'"\r\npause\r\n'
    (REPORT/'start-authorized-oracles.cmd').write_bytes(cmd.encode('utf-8'))
    save(REPORT/'CHECKPOINT.json',dict(status='prepared_awaiting_personal_authentication',accepted=0,planned=66,service_started=False,baseline_accepted=13))
    print(json.dumps(dict(status='deployed_not_started',independently_verified_files=len(files),jobs=66,unit=UNIT)))


if __name__=='__main__':main()
