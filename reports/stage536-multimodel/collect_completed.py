"""Download bounded, completed Stage536 evidence; never read trace/model payloads."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
MODELS = {'smollm2-17b': 'stage536-smollm17-pilot-v1',
          'qwen25-7b': 'stage536-qwen-large-pilot-v1',
          'qwen25-14b': 'stage536-qwen-large-pilot-v1'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model', required=True, choices=MODELS)
    p.add_argument('--output', required=True)
    a = p.parse_args()
    out = (ROOT / a.output).resolve()
    assert out.parent == ROOT and not out.exists(), 'new direct evidence directory required'
    remote = 'MODEL = ' + repr(a.model) + '\nCAMPAIGN = ' + repr(MODELS[a.model]) + '\n' + r'''
import base64,hashlib,json
from pathlib import Path
base=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
root=base/CAMPAIGN; model=root/MODEL
manifest=json.loads((root/'manifest.json').read_text())
state=json.loads((root/'state.json').read_text())
completed=state.get('completed',{}).get(MODEL,[])
if state['status']=='completed':
    assert state['validated_cases']==7*len(manifest['models'])
    completed=list(json.loads((model/'results.json').read_text()))
cases=[c for c in manifest['cases'] if c in completed]
assert cases and cases[0]=='baseline', 'completed baseline is required'
paths={name:root/name for name in ('manifest.json','driver-sha256.json','state.json','resources-current.json','launch.json')}
for rel in ('contract.json','mmu.cfg','layout-identity.json','results.json',
            'capture/conversion.json','capture/capture-check.json','capture/validation.json',
            'capture/trace.sha256','capture/workload.json'):
    paths['model/'+rel]=model/rel
for case in cases:
    assert json.loads((model/'replays'/case/'validation.json').read_text())['status']=='passed'
    for name in ('replay.json','results.json','validation.json','config.json','resources.txt'):
        rel='replays/'+case+'/'+name;paths['model/'+rel]=model/rel
old=base/'stage535-llm-oracle-v1-driver-source/campaign.py'
paths['validation-source.py']=old
answer={}
for rel,p in paths.items():
    assert p.is_file() and not p.is_symlink() and p.stat().st_size<2*1024**2, str(p)
    raw=p.read_bytes();answer[rel]=dict(sha256=hashlib.sha256(raw).hexdigest(),data=base64.b64encode(raw).decode())
assert answer['validation-source.py']['sha256']==manifest['frozen_tools'][str(old)]
frozen=json.loads((root/'driver-sha256.json').read_text())
actual={name:hashlib.sha256((base/'stage536-multimodel-v1-driver-source'/name).read_bytes()).hexdigest() for name in frozen}
assert actual==frozen, 'running driver provenance changed'
print(json.dumps(dict(model=MODEL,campaign=CAMPAIGN,cases=cases,files=answer,driver_identity_verified=True)))
'''
    command = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', '-i',
               'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server', 'pim-server', 'python3', '-']
    result = subprocess.run(command, input=remote.encode(), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=55)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace'))
    payload = json.loads(result.stdout)
    decoded = {}
    for rel, row in payload['files'].items():
        target = (out / rel).resolve()
        assert target.is_relative_to(out)
        raw = base64.b64decode(row['data'], validate=True)
        assert hashlib.sha256(raw).hexdigest() == row['sha256']
        decoded[rel] = raw
    out.mkdir()
    for rel, raw in decoded.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    hashes = {rel: row['sha256'] for rel, row in payload.pop('files').items()}
    (out / 'DOWNLOADED_SHA256.json').write_bytes((json.dumps(hashes, indent=2) + '\n').encode())
    (out / 'COLLECTION.json').write_bytes((json.dumps(payload, indent=2) + '\n').encode())
    print(json.dumps(dict(status='passed', output=str(out), cases=payload['cases'],
                          files=len(hashes), bytes=sum(map(len, decoded.values())))))


if __name__ == '__main__':
    main()
