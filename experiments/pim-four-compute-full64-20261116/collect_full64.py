"""Mirror this finite full64 job's small accepted evidence from server tmpfs to the local report."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

REPO = Path(__file__).resolve().parents[2]
REPORT = REPO/'reports/pim-qwen32b-full-decode-20261117'
STATE = REPO/'.tmp/full64-collection'
ROLES = ('baseline', 'mshr-release')
WARMS = ('token1', 'layer1', 'layer4')
# Only completed, small evidence files are eligible for transport.
REMOTE = """
import base64, hashlib, json
from pathlib import Path
r = Path('/tmp/pim-qwen32b-full64-20261117')
load = lambda p: json.loads(p.read_bytes())
files = {}
def offer(key, path):
    if key in known or not path.is_file(): return
    if path.stat().st_size > 8*1024**2: raise ValueError('unexpected receipt size '+key)
    data = path.read_bytes()
    files[key] = [hashlib.sha256(data).hexdigest(), base64.b64encode(data).decode()]
cap = r/'capture'
for name in ('capture-failure.json','spool-failure.json'):
    offer('failures/'+name, r/name)
if (cap/'capture.json').is_file():
    for name in ('capture.json','markers.jsonl','workload.json','inventory.json','routing.json','spool.json'):
        offer('capture/'+name,cap/name)
phases = {}
for role in ('baseline','mshr-release'):
    phase = load(r/role/'state.json')
    phases[role] = phase['status']
    if phase['status']=='failed':
        offer('failures/'+role+'.json',r/role/'state.json')
    for warm in ('token1','layer1','layer4'):
        window = r/role/warm
        receipt = window/'accepted.json'
        if not receipt.exists(): continue
        attempt = r/load(receipt)['attempt']
        if attempt.parent != window or not attempt.name.isdecimal(): raise ValueError('attempt location changed')
        prefix = role+'/'+warm+'/'
        for name in ('output.json','sim.log','input.json'):
            offer(prefix+name,attempt/name)
        offer(prefix+'accepted.json',receipt)
for warm in ('token1','layer1','layer4'):
    offer('paired-'+warm+'.json', r/('paired-'+warm+'.json'))
spool = cap/'spool-state.json'
capture = load(cap/'state.json')
print(json.dumps(dict(files=files,phases=phases,capture=capture['status'],
    capture_failed=any((r/p).exists() for p in ('capture-failure.json','spool-failure.json')),
    compressed_bytes=(load(spool).get('bytes',0) if spool.exists() else 0))))
"""


def save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+'.partial')
    tmp.write_bytes(content)
    os.replace(tmp, path)


def allowed(name):
    return bool(re.fullmatch(r'(baseline|mshr-release)/(token1|layer1|layer4)/(input\.json|output\.json|sim\.log|accepted\.json)|'
        r'capture/(capture\.json|markers\.jsonl|workload\.json|inventory\.json|routing\.json|spool\.json)|'
        r'failures/(capture-failure|spool-failure|baseline|mshr-release)\.json|paired-(token1|layer1|layer4)\.json',name))


def verify():
    for f in REPORT.glob('*/*/accepted.json'):
        receipt = json.loads(f.read_bytes())
        output = (f.parent/'output.json').read_bytes()
        source = json.loads((f.parent/'input.json').read_bytes())
        last = (f.parent/'sim.log').read_bytes().splitlines()[-1]
        if (hashlib.sha256(output).hexdigest() != receipt['metrics']['output_sha256']
                or json.loads(last) != json.loads(output)['summary'] or source != receipt['input']):
            raise ValueError('local evidence disagrees with accepted receipt: '+str(f))
    for f in REPORT.glob('paired-*.json'):
        warm = f.stem.removeprefix('paired-')
        a,b = [json.loads((REPORT/role/warm/'accepted.json').read_bytes()) for role in ROLES]
        pair = json.loads(f.read_bytes())
        if (a['input'] != b['input'] or pair['input_sha256'] != a['input']['submitted_sha256']
                or pair['baseline_output_sha256'] != a['metrics']['output_sha256']
                or pair['digest'] != b['metrics']['output_sha256']
                or pair['speedup'] != a['metrics']['measured_cycles']/b['metrics']['measured_cycles']):
            raise ValueError('full-token pair validation failed: '+warm)
    final = REPORT/'capture/capture.json'
    if final.exists():
        info = json.loads(final.read_bytes())
        for name, digest in info['metadata_sha256'].items():
            if not allowed('capture/'+name) or hashlib.sha256((final.parent/name).read_bytes()).hexdigest() != digest:
                raise ValueError('capture metadata failed integrity: '+name)


def poll(identity):
    known = sorted(p.relative_to(REPORT).as_posix() for p in REPORT.rglob('*') if p.is_file()
                   and allowed(p.relative_to(REPORT).as_posix()))
    ssh = ['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes']
    if identity:
        ssh.extend(['-i',str(identity)])
    response = subprocess.run([*ssh,'pim-server','python3 -B -'],input=('known='+repr(known)+'\n'+REMOTE).encode(),
                              capture_output=True, check=True, timeout=120)
    result = json.loads(response.stdout)
    for name, (digest, encoded) in result.pop('files').items():
        if not allowed(name):
            raise ValueError('unrecognized receipt name '+name)
        data = base64.b64decode(encoded,validate=True)
        if hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError('receipt checksum mismatch '+name)
        save(REPORT/name,data)
    verify()
    pairs = [w for w in WARMS if (REPORT/('paired-'+w+'.json')).is_file()]
    all_stopped = all(status in ('failed','completed') for status in result['phases'].values())
    status = ('completed' if len(pairs)==3 else 'failed' if result['capture_failed'] or all_stopped else 'running')
    snapshot = dict(status=status, checked=time.strftime('%Y-%m-%dT%H:%M:%S%z'), pairs=pairs, **result)
    data = (json.dumps(snapshot,indent=2)+'\n').encode()
    save(STATE/'latest.json',data)
    if status in ('completed','failed'):
        save(REPORT/'closeout.json',data)
    return status


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--identity', type=Path)
    parser.add_argument('--follow', action='store_true')
    args = parser.parse_args()
    while True:
        try:
            status = poll(args.identity)
        except (subprocess.SubprocessError, OSError) as error:
            if not args.follow: raise
            save(STATE/'last-connection-error.txt',(time.ctime()+' '+str(error)+'\n').encode())
            status = 'retry'
        if not args.follow or status in ('completed','failed'): break
        time.sleep(180)
