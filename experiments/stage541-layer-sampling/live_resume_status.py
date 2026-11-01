"""Read-only small status/progress and actual identities for the resumed queue."""
import json
from remote_access import call, REPORT

if __name__=='__main__':
    x=call(r'''
import json,os,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1');sys.path.insert(0,str(r))
from remote_common import identity,snapshot
state=json.loads((r/'state.json').read_text())
old=json.loads((r/'resume-controller.launch.json').read_text())
try:live=identity(old['pid'])
except FileNotFoundError:live=None
out=dict(time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),state=state,
 recorded_controller=old,actual_controller=live,identity_matches=old==live,processes=[])
if live:
 out['resources']=snapshot(old['pid'])
 rel=next(x.split(':',2)[2] for x in Path(f'/proc/{old["pid"]}/cgroup').read_text().splitlines() if x.startswith('0:'))
 cg=Path('/sys/fs/cgroup')/rel.lstrip('/')
 out['private_cgroup']=dict(path=str(cg),values={k:(cg/k).read_text().strip() for k in ('memory.swap.max','memory.swap.current','memory.events')})
for p in Path('/proc').iterdir():
 if not p.name.isdigit() or int(p.name)==os.getpid():continue
 try:
  cmd=(p/'cmdline').read_bytes().decode(errors='replace')
  if str(r) in cmd:
   ident=identity(int(p.name));ident['affinity']=sorted(os.sched_getaffinity(int(p.name)))
   out['processes'].append(ident)
 except (OSError,ValueError):pass
out['events_tail']=(r/'events.jsonl').read_text().splitlines()[-6:]
current=state.get('current') or ''
paths=[r/'build-runs'/('prepare-'+current)/'log.txt',r/'runs'/current/'producer.log',r/'runs'/current/'simulator.log',r/'resume-controller.log']
out['logs']={}
for p in paths:
 if not p.is_file():continue
 with p.open('rb') as f:
  f.seek(max(0,p.stat().st_size-5000));tail=f.read().decode(errors='replace').splitlines()[-6:]
 out['logs'][str(p.relative_to(r))]=tail
print(json.dumps(out))
''')
    dest=REPORT/'milestones'/('resume-live-'+x['time'].replace('-','').replace(':','')+'.json')
    dest.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    x['state']={k:x['state'][k] for k in ('status','current','resume_started') if k in x['state']}
    print(json.dumps(x,indent=2))
