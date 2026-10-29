"""Explicit deploy/status/collection for this finite experiment only."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
REPORT = REPO/'reports/latpc-science-full-pages-20261029'
REMOTE = '/dev/shm/pim-latpc-science-20261029-v1'


def call(code, payload=None):
    command = "python3 -B -c 'exec(bytes.fromhex(\"" + code.encode().hex() + "\"))'"
    p = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
                        '-o', 'ServerAliveInterval=15', '-i',
                        'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server', 'pim-server', command],
                       input=json.dumps(payload or {}).encode(), capture_output=True, timeout=60)
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors='replace'))
    return json.loads(p.stdout)


def save(name, value):
    REPORT.mkdir(exist_ok=True)
    (REPORT/name).write_text(json.dumps(value, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')


def deploy():
    files = {p.name:base64.b64encode(p.read_bytes()).decode() for p in
             [HERE/'controller.py', HERE/'validate_case.py', HERE/'baseline-template.json']}
    result = call('''
import base64,hashlib,json,os,subprocess,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-latpc-science-20261029-v1')
assert not r.exists(), 'refuse duplicate controller or overwrite'
x=json.load(sys.stdin)
assert set(x)=={'controller.py','validate_case.py','baseline-template.json'}
available=next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))
assert available>=34*1024**3
cpu4=Path('/sys/devices/system/cpu/cpu4/topology/thread_siblings_list').read_text().strip()
assert cpu4=='4,32', cpu4
r.mkdir()
for name,b in x.items():
 data=base64.b64decode(b);assert len(data)<1024**2;(r/name).write_bytes(data)
with (r/'controller.log').open('xb') as log:
 p=subprocess.Popen(['python3','-B',str(r/'controller.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,cwd=r,start_new_session=True)
for _ in range(100):
 st=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()
 ident=dict(pid=p.pid,start_ticks=int(st[19]),pgid=int(st[2]),sid=int(st[3]),command=Path(f'/proc/{p.pid}/cmdline').read_bytes().replace(b'\\0',b' ').decode())
 if ident['command'].split()==['python3','-B',str(r/'controller.py')]:break
 time.sleep(.01)
assert ident['command'].split()==['python3','-B',str(r/'controller.py')]
out=dict(identity=ident,files={name:hashlib.sha256((r/name).read_bytes()).hexdigest() for name in x})
(r/'launch.json').write_text(json.dumps(out)+'\\n')
print(json.dumps(out))
''', files)
    save('launch.json', result)
    print(json.dumps(result, ensure_ascii=False))


def status():
    result = call('''
import json
from pathlib import Path
r=Path('/dev/shm/pim-latpc-science-20261029-v1')
s=json.loads((r/'state.json').read_text())
rows=s.pop('completed');s['completed_count']=len(rows);s['formal_completed']=sum(not x['gate'] for x in rows);s['gate_completed']=sum(x['gate'] for x in rows);s['recent_completed']=[{k:x[k] for k in ('label','status','seconds')} for x in rows[-2:]]
if (r/'resources-current.json').exists():
 x=json.loads((r/'resources-current.json').read_text());s['resources']={k:v for k,v in x.items() if k!='processes'}
ident=json.loads((r/'launch.json').read_text())['identity'];p=Path('/proc')/str(ident['pid'])
if p.exists():
 st=(p/'stat').read_text().split(') ',1)[1].split();cmd=(p/'cmdline').read_bytes().replace(b'\\0',b' ').decode()
 s['controller_verified']=(int(st[19])==ident['start_ticks'] and int(st[2])==ident['pgid'] and int(st[3])==ident['sid'] and cmd.split()==['python3','-B',str(r/'controller.py')])
 s['controller_identity_now']=dict(pid=ident['pid'],start_ticks=int(st[19]),pgid=int(st[2]),sid=int(st[3]),command=cmd)
 s['initial_command_capture_empty']=not ident['command']
else:s['controller_verified']=False
s['latest_launches']=[json.loads(p.read_text()) for p in sorted((r/'runs').glob('*/launch.json'),key=lambda p:p.stat().st_mtime)[-1:]]
s['log_tail']=(r/'controller.log').read_text()[-2000:]
print(json.dumps(s))
''')
    save('CHECKPOINT.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def resume_export_fix():
    result = call('''
import base64,hashlib,json,subprocess,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-latpc-science-20261029-v1');x=json.load(sys.stdin)
s=json.loads((r/'state.json').read_text());assert s['status']=='failed' and not s['completed']
assert "KeyError('pim_instructions')" in s['error']
ids=[json.loads((r/'launch.json').read_text())['identity']]
ids.extend(json.loads(p.read_text())['identity'] for p in (r/'runs').glob('*/launch.json'))
for ident in ids:
 p=Path('/proc')/str(ident['pid'])
 if p.exists():
  st=(p/'stat').read_text().split(') ',1)[1].split()
  assert int(st[19])!=ident['start_ticks'] or st[0]=='Z', 'recorded process still live'
for name in ('controller.py','state.json','launch.json','plan.json','controller.log'):
 target=r/('initial-'+name);assert not target.exists();target.write_bytes((r/name).read_bytes())
data=base64.b64decode(x['controller']);assert len(data)<1024**2;(r/'controller.py').write_bytes(data)
with (r/'controller-resume.log').open('xb') as log:
 p=subprocess.Popen(['python3','-B',str(r/'controller.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,cwd=r,start_new_session=True)
for _ in range(100):
 st=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()
 cmd=Path(f'/proc/{p.pid}/cmdline').read_bytes().replace(b'\\0',b' ').decode()
 if cmd.split()==['python3','-B',str(r/'controller.py')]:break
 time.sleep(.01)
assert cmd.split()==['python3','-B',str(r/'controller.py')]
ident=dict(pid=p.pid,start_ticks=int(st[19]),pgid=int(st[2]),sid=int(st[3]),command=cmd)
out=dict(identity=ident,controller_sha256=hashlib.sha256(data).hexdigest(),recovery='revalidate existing completed pilot, no simulation rerun')
(r/'launch.json').write_text(json.dumps(out)+'\\n')
print(json.dumps(out))
''', dict(controller=base64.b64encode((HERE/'controller.py').read_bytes()).decode()))
    save('launch-export-fix.json', result)
    print(json.dumps(result))


def collect():
    result = call('''
import base64,hashlib,json
from pathlib import Path
r=Path('/dev/shm/pim-latpc-science-20261029-v1')
s=json.loads((r/'state.json').read_text())
paths=[r/n for n in ('state.json','plan.json','launch.json','resources-current.json','controller.log','controller.py','validate_case.py','baseline-template.json') if (r/n).exists()]
paths.extend(p for p in r.glob('initial-*') if p.is_file())
if (r/'controller-resume.log').exists():paths.append(r/'controller-resume.log')
for row in s['completed']:
 d=r/'runs'/row['label'];paths.extend(p for p in d.iterdir() if p.is_file())
for d in (r/'runs').iterdir():
 if (d/'result.json').exists():paths.extend(p for p in d.iterdir() if p.is_file())
paths=list(dict.fromkeys(paths))
paths.extend(p for p in (r/'layouts').glob('*.json'))
assert sum(p.stat().st_size for p in paths)<64*1024**2
out={}
for p in paths:
 b=p.read_bytes();assert len(b)<16*1024**2;out[str(p.relative_to(r))]=dict(sha256=hashlib.sha256(b).hexdigest(),data=base64.b64encode(b).decode())
print(json.dumps(out))
''')
    dst = REPORT/'evidence'
    checked = {}
    for name, entry in result.items():
        p = dst/name
        if not p.resolve().is_relative_to(dst.resolve()):
            raise ValueError('unsafe export path')
        data = base64.b64decode(entry['data'])
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise ValueError('export hash mismatch')
        if p.exists() and name.startswith('runs/') and p.read_bytes() != data:
            recovered = (p.name == 'result.json' and
                         json.loads(data).get('recovered_from_sha256') == hashlib.sha256(p.read_bytes()).hexdigest())
            if not recovered:
                raise ValueError('completed evidence changed: '+name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        checked[name] = entry['sha256']
    from validate_case import validate
    state = json.loads((dst/'state.json').read_text())
    for row in state['completed']:
        d = dst/'runs'/row['label']
        contract = json.loads((d/'input-contract.json').read_text())
        output = json.loads((d/'output.json').read_text())
        original = json.loads((d/'metrics.json').read_text())
        derived = validate(output, contract, contract['job'], row['case'])
        if any(original[k] != v for k, v in derived.items()):
            raise ValueError('independent metric mismatch')
        for f in ('output','metrics'):
            if checked['runs/'+row['label']+'/'+f+'.json'] != row[f+'_sha256']:
                raise ValueError('server manifest mismatch')
    save('collection.json', dict(files=checked, validated=len(state['completed']), status=state['status']))
    print(json.dumps(dict(files=len(checked), validated=len(state['completed']), status=state['status'])))


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['deploy','status','collect','resume-export-fix']);a=p.parse_args()
    {'deploy':deploy,'status':status,'collect':collect,'resume-export-fix':resume_export_fix}[a.action]()
