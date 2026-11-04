"""Verify completed evidence, then release only this task's enumerated tmpfs files."""
import json
import shlex
from client import REPORT,ROOT,UNIT,read,remote,save

def main():
    assert read(REPORT/'COMPLETE.json')['accepted']==14
    assert len(list((REPORT/'accepted').glob('*.json')))==14
    assert read(REPORT/'summary.json')['resources']['swap']==0
    inventory=read(REPORT/'remote-files.json')
    identities=[]
    evidence={}
    for f in (REPORT/'raw').glob('*/launch.json'):
        l=read(f);identities.extend([l['sim'],l['producer']])
    for f in (REPORT/'raw').glob('*/accepted.json'):
        evidence.update({f.parent.name+'/'+n:d for n,d in read(f)['evidence'].items()})
    contract=dict(root=ROOT,unit=UNIT,inventory=inventory,identities=identities,evidence=evidence,
                  inputs={s['file']:s['bytes'] for s in read(REPORT/'manifest.json')['models'].values()})
    code=r'''
import hashlib,json,os,subprocess,time,sys
from pathlib import Path
c=json.load(sys.stdin);root=Path(c['root']);assert root==Path('/dev/shm/pim-llm-translation-queues-20261104-v2') and root.resolve()==root and not root.is_symlink()
p=subprocess.check_output(['systemctl','--user','show',c['unit']+'.service','-p','ActiveState','-p','MainPID','-p','LoadState','-p','ControlGroup'],text=True)
props=dict(x.split('=',1) for x in p.splitlines());assert props['MainPID']=='0' and props['ActiveState']!='active',props
for e in c['identities']:
 d=Path('/proc')/str(e['pid'])
 try:tick=int((d/'stat').read_text().rsplit(')',1)[1].split()[19])
 except (FileNotFoundError,ProcessLookupError):continue
 assert tick!=e['start_ticks'],('task process remains',e)
for d in Path('/proc').iterdir():
 if not d.name.isdigit() or int(d.name)==os.getpid():continue
 try:args=(d/'cmdline').read_bytes().split(b'\0')
 except (FileNotFoundError,ProcessLookupError,PermissionError):continue
 assert not any(a.startswith((c['root']+'/').encode()) for a in args),('task child remains',d.name)
released=0;count=0;checked=0
if root.exists():
 actual=sorted(str(p.relative_to(root)) for p in root.rglob('*') if p.is_file())
 assert actual==sorted(c['inventory']),'inventory changed'
 assert not any(p.is_symlink() for p in root.rglob('*'))
 for n,h in c['evidence'].items():
  p=root/n;assert p.resolve().is_relative_to(root)
  with p.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==h,n
  checked+=1
 for n,size in c['inputs'].items():assert (root/n).stat().st_size==size
 # Each path was enumerated above. No recursive delete, no historical paths.
 for n in actual:
  p=root/n;assert p.resolve().is_relative_to(root);released+=p.stat().st_size;p.unlink();count+=1
 for p in sorted((p for p in root.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):p.rmdir()
 root.rmdir()
assert not root.exists()
print(json.dumps(dict(utc=time.time(),service=props,processes_absent=True,root_absent=True,released_bytes=released,files=count,evidence_sha_checked=checked)))
'''
    r=remote('python3 -B -c '+shlex.quote(code),input=json.dumps(contract).encode(),capture_output=True,timeout=60)
    result=json.loads(r.stdout);save(REPORT/'closeout.json',result)
    print(json.dumps(result))
if __name__=='__main__':main()
