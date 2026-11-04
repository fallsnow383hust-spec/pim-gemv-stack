"""Read-only remote identities and resource snapshot. No recovery or launch."""
import json
import shlex
import sys
from client import remote,ROOT,REPORT,save
SCRIPT=r'''
import os,json,subprocess,time
from pathlib import Path
root=Path(ROOT_VALUE);unit=root.name+'.service'
props=subprocess.check_output(['systemctl','--user','show',unit,'-p','MainPID','-p','ActiveState','-p','LoadState','-p','ControlGroup','-p','MemoryMax','-p','MemorySwapMax'],text=True)
actual=[]
if root.exists():
 for p in sorted(root.glob('*/launch.json')):
  if p.parent.name.startswith('gate-'):continue
  for role,expected in [(r,json.loads(p.read_text())[r]) for r in ['sim','producer']]:
   pid=expected['pid'];d=Path('/proc')/str(pid)
   try:
    now=dict(pid=pid,start_ticks=int((d/'stat').read_text().rsplit(')',1)[1].split()[19]),command=(d/'cmdline').read_bytes().replace(b'\0',b' ').decode(),pgid=os.getpgid(pid),sid=os.getsid(pid),affinity=sorted(os.sched_getaffinity(pid)))
   except (FileNotFoundError,ProcessLookupError):actual.append(dict(case=p.parent.name,role=role,exited=True));continue
   if now['start_ticks']!=expected['start_ticks']:
    actual.append(dict(case=p.parent.name,role=role,exited=True,pid_reused=True));continue
   assert expected==now,(expected,now)
   actual.append(dict(case=p.parent.name,role=role,identity_matches=True,identity=now))
 resource=None
 if (root/'resources.jsonl').exists():
  with (root/'resources.jsonl').open('rb') as f:
   f.seek(max(0,(root/'resources.jsonl').stat().st_size-32768));lines=f.read().splitlines()
  for l in reversed(lines):
   try:resource=json.loads(l);break
   except json.JSONDecodeError:continue
else:resource=None
print(json.dumps(dict(utc=time.time(),root_exists=root.exists(),service=props,last_resource=resource,processes=actual)))
'''
if __name__=='__main__':
    row=json.loads(remote('python3 -B -c '+shlex.quote(SCRIPT.replace('ROOT_VALUE',repr(ROOT))),capture_output=True,timeout=35).stdout)
    if '--save' in sys.argv:save(REPORT/'live-identity-latest.json',row)
    print(json.dumps(row,indent=1))
