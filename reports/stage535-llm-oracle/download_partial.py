"""Retrieve only completed case JSON and small capture evidence, never trace data."""
from pathlib import Path
import argparse, base64, hashlib, json, subprocess
root=Path(__file__).resolve().parent
p=argparse.ArgumentParser()
p.add_argument('--output',default='partial-evidence-20261026-0900')
p.add_argument('--cases',nargs='+',default=['baseline','pim_l1','pim_stlb','pim_pwc'],
    choices=['baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc'])
a=p.parse_args();out=(root/a.output).resolve();assert out.parent==root
assert not out.exists();out.mkdir()
remote=r'''
import base64,hashlib,json
from pathlib import Path
r=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage535-full28-w8-m8-v1')
paths=['manifest.json','layout-identity.json','capture/conversion.json','capture/validation.json','capture/trace.sha256','mmu.cfg']
for case in SELECTED_CASES:
    assert json.loads((r/'replays'/case/'validation.json').read_text())['status']=='passed'
    paths.extend('replays/'+case+'/'+name for name in ('replay.json','results.json','validation.json','config.json','resources.txt'))
answer={}
for rel in paths:
    p=r/rel;assert p.is_file() and p.stat().st_size<2*1024**2
    b=p.read_bytes();answer[rel]=dict(sha256=hashlib.sha256(b).hexdigest(),data=base64.b64encode(b).decode())
print(json.dumps(answer))
'''
remote='SELECTED_CASES='+repr(a.cases)+'\n'+remote
command=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server','python3','-']
r=subprocess.run(command,input=remote.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,check=True)
payload=json.loads(r.stdout);manifest={}
for rel,row in payload.items():
    p=(out/rel).resolve();assert p.is_relative_to(out.resolve())
    b=base64.b64decode(row['data']);assert hashlib.sha256(b).hexdigest()==row['sha256']
    p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);manifest[rel]=row['sha256']
(out/'DOWNLOADED_SHA256.json').write_bytes((json.dumps(manifest,indent=2)+'\n').encode())
print(json.dumps(dict(status='passed',files=len(manifest),bytes=sum((out/p).stat().st_size for p in manifest))))
