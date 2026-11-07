"""Upload only this experiment's small sources to a newly created tmpfs directory."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import time

REPO=Path(__file__).resolve().parents[2]
OUT=REPO/'reports/pt5-oracle-20261107'
ROOT='/dev/shm/pim-pt5-oracle-20261107-v1'
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','pim-server']


def main():
    paths={p.relative_to(OUT).as_posix():p for p in (OUT/'source').rglob('*') if p.is_file()}
    paths['source-manifest.json']=OUT/'source-manifest.json'
    paths['build_remote.py']=Path(__file__).parent/'build_remote.py'
    files={k:base64.b64encode(p.read_bytes()).decode() for k,p in paths.items()}
    assert sum(p.stat().st_size for p in paths.values())<2*1024**2
    code='''import base64,hashlib,json,pathlib,shutil
root=pathlib.Path('/dev/shm/pim-pt5-oracle-20261107-v1')
assert shutil.disk_usage('/dev/shm').free>512*1024**2
mem=int(next(s.split()[1] for s in pathlib.Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:')))*1024
assert mem>34*1024**3
root.mkdir(exist_ok=False)
files=json.loads(base64.b64decode(PAYLOAD))
receipt={}
for rel, encoded in files.items():
    path=root/rel
    assert path.resolve().is_relative_to(root.resolve())
    data=base64.b64decode(encoded)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(data)
    receipt[rel]=hashlib.sha256(path.read_bytes()).hexdigest()
print(json.dumps(dict(root=str(root),sha256=receipt,formal_cases_started=0)))
'''
    payload=base64.b64encode(json.dumps(files).encode()).decode()
    code=code.replace('PAYLOAD',repr(payload))
    r=subprocess.run(SSH+['python3','-'],input=code.encode(),capture_output=True,timeout=60)
    receipt=dict(time=time.time(),returncode=r.returncode,stderr=r.stderr.decode(errors='replace'))
    if r.returncode==0:
        server=json.loads(r.stdout)
        assert all(server['sha256'][k]==hashlib.sha256(p.read_bytes()).hexdigest() for k,p in paths.items())
        receipt.update(server)
    (OUT/'build-deployment.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(returncode=r.returncode,root=ROOT,files=len(paths),stderr=receipt['stderr'])))
    if r.returncode:raise RuntimeError('deployment failed; inspect retained receipt')


if __name__=='__main__':main()
