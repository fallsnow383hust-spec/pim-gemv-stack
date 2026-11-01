"""Mirror bounded evidence and one requested sample archive to Windows."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import time
import threading
from contextlib import contextmanager
from remote_access import call,REPORT
from summarize import main as summarize

INVENTORY='''
import json,sys
from pathlib import Path
sys.path.insert(0,'/dev/shm/pim-stage541-20261029-v1')
from remote_common import ROOT,identity
out=dict(files=[],state=None,archive=None,live={})
for n,k in [('state.json','state'),('archive-request.json','archive'),('active.json','active'),('resources-current.json','resources')]:
 p=ROOT/n
 if p.exists():out[k]=json.loads(p.read_text())
pointer=ROOT/'controller-current.json'
launch_file=json.loads(pointer.read_text())['launch_file'] if pointer.exists() else 'controller.py.launch.json'
assert launch_file in ('controller.py.launch.json','resume-controller.launch.json')
launch=json.loads((ROOT/launch_file).read_text())
out['controller_launch_file']=launch_file
try:out['live']['controller']=identity(launch['pid']);out['controller_identity_matches']=out['live']['controller']==launch
except FileNotFoundError:out['live']['controller']=None;out['controller_identity_matches']=False
for role,old in out.get('active',{}).get('processes',{}).items():
 try:now=identity(old['pid']);out['live'][role]=dict(identity=now,matches=now==old)
 except FileNotFoundError:out['live'][role]=None
for p in ROOT.rglob('*'):
 if not p.is_file() or p.suffix not in ('.json','.jsonl','.py','.cc','.patch','.txt','.log'):continue
 rel=str(p.relative_to(ROOT))
 if rel.startswith('runs/') and not (p.parent/'result.json').exists():continue
 st=p.stat()
 if st.st_size>16*1024**2:continue
 out['files'].append(dict(path=rel,bytes=st.st_size,mtime_ns=st.st_mtime_ns))
print(json.dumps(out))
'''
FETCH='''
import base64,hashlib,json,sys
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1').resolve();x=json.load(sys.stdin);out={};size=0
for rel in x['paths']:
 p=(r/rel).resolve();assert p.is_relative_to(r) and p.is_file()
 data=p.read_bytes();size+=len(data);assert len(data)<=16*1024**2 and size<=32*1024**2
 out[rel]=dict(data=base64.b64encode(data).decode(),sha256=hashlib.sha256(data).hexdigest())
print(json.dumps(out))
'''
ARCHIVE='''
import json,shutil,sys
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1').resolve();x=json.load(sys.stdin)
p=(r/x['relative_path']).resolve();assert p.is_relative_to(r/'cache') and p.name=='trace.jsonl.gz'
assert p.stat().st_size==x['bytes']<=384*1024**2
with p.open('rb') as f:shutil.copyfileobj(f,sys.stdout.buffer,65536)
'''

def download(request):
    out=REPORT/'traces';out.mkdir(exist_ok=True)
    label=request['label'];need_label=all(c.isalnum() or c in '-_' for c in label)
    if not need_label:raise ValueError('invalid archive label')
    dest=out/(label+'.jsonl.gz');receipt=out/(label+'.receipt.json')
    if receipt.exists():
        prior=json.loads(receipt.read_text())
        if prior['sha256']!=request['sha256'] or not dest.exists() or dest.stat().st_size!=request['bytes']:
            raise ValueError('archive receipt mismatch')
    else:
        total=sum(p.stat().st_size for p in out.iterdir() if p.is_file())
        if total+request['bytes']>8*1024**3:raise RuntimeError('local sample archive 8 GiB cap')
        partial=out/(label+f'.partial-{time.time_ns()}')
        command="python3 -B -c 'exec(bytes.fromhex(\""+ARCHIVE.encode().hex()+"\"))'"
        argv=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15',
              '-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3',
              '-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',command]
        h=hashlib.sha256();n=0
        with partial.open('xb') as target:
            p=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            expired=threading.Event()
            def stop_stalled_transfer():
                expired.set()
                try:p.terminate()
                except OSError:pass
            watchdog=threading.Timer(900,stop_stalled_transfer)
            watchdog.daemon=True;watchdog.start()
            p.stdin.write(json.dumps(request).encode());p.stdin.close()
            try:
                for block in iter(lambda:p.stdout.read(65536),b''):
                    n+=len(block)
                    if n>request['bytes']:raise RuntimeError('archive overflow')
                    target.write(block);h.update(block)
                stderr=p.stderr.read();rc=p.wait(timeout=30)
                if expired.is_set():raise TimeoutError('new-sample transfer exceeded 900 seconds; partial retained')
                if rc:raise RuntimeError(stderr.decode())
            except BaseException:
                p.terminate();p.wait(timeout=10);raise
            finally:watchdog.cancel()
        if n!=request['bytes'] or h.hexdigest()!=request['sha256']:raise ValueError('archive SHA mismatch; partial retained')
        if dest.exists():raise ValueError('refusing to overwrite existing archive')
        partial.replace(dest);receipt.write_text(json.dumps(dict(request,verified_locally=True),indent=2)+'\n')
    ack={k:request[k] for k in ('label','bytes','sha256')};ack['local_path']=str(dest)
    call("""
import json,sys
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1');x=json.load(sys.stdin)
request=json.loads((r/'archive-request.json').read_text())
assert all(x[k]==request[k] for k in ('label','bytes','sha256'))
p=r/'archive-ack.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x));tmp.replace(p)
print(json.dumps(dict(acknowledged=True)))
""",ack)

@contextmanager
def collection_lock():
    """OS lock releases on exit/crash; never trust a lock file's stale PID."""
    path=REPORT/'collector.lock'
    with path.open('a+b') as f:
        if path.stat().st_size==0:f.write(b'0');f.flush()
        f.seek(0)
        if __import__('os').name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            try:yield
            finally:
                f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:yield
            finally:fcntl.flock(f,fcntl.LOCK_UN)


def _collect():
    evidence=REPORT/'evidence';evidence.mkdir(exist_ok=True)
    manifest=REPORT/'mirror-manifest.json'
    prior=json.loads(manifest.read_text()) if manifest.exists() else {}
    snap=call(INVENTORY)
    wanted=[x for x in snap['files'] if prior.get(x['path'],{}).get('mtime_ns')!=x['mtime_ns'] or prior.get(x['path'],{}).get('bytes')!=x['bytes']]
    batch=[];size=0
    def receive(batch):
        if not batch:return
        data=call(FETCH,dict(paths=[x['path'] for x in batch]))
        for info in batch:
            rel=info['path'];item=data[rel];raw=base64.b64decode(item['data'])
            if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('small file SHA mismatch')
            path=(evidence/rel).resolve()
            if not path.is_relative_to(evidence.resolve()):raise ValueError('export path escape')
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_bytes(raw);tmp.replace(path)
            prior[rel]=dict(info,sha256=item['sha256'])
    for x in wanted:
        if batch and size+x['bytes']>24*1024**2:receive(batch);batch=[];size=0
        batch.append(x);size+=x['bytes']
    receive(batch)
    manifest.write_text(json.dumps(prior,indent=2)+'\n',encoding='utf-8')
    if snap.get('archive'):
        request=snap['archive']
        # Archived RAM copies may already be gone; receipts permit a no-download ack.
        download(request)
    validation=summarize()
    checkpoint=dict(time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),state=snap['state'],
        live=snap['live'],controller_identity_matches=snap['controller_identity_matches'],
        active=snap.get('active'),resources=snap.get('resources'),
        locally_validated=validation['validated_cases'],formal_validated=validation['formal_cases'],
        estimates=len(validation['estimates']),completed=validation['all_formal_cases_complete'],
        no_large_models_run=True,controller_launch_file=snap.get('controller_launch_file','controller.py.launch.json'))
    p=REPORT/'CHECKPOINT.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(checkpoint,indent=2)+'\n');tmp.replace(p)
    return checkpoint


def main():
    with collection_lock():return _collect()

if __name__=='__main__':
    x=main();print(json.dumps(dict(status=x['state']['status'],current=x['state']['current'],
        gates_and_cases=x['locally_validated'],formal=x['formal_validated'],identity_ok=x['controller_identity_matches'])))
