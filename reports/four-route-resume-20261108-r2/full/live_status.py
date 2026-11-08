"""Read-only actual-process verification; never launches or resumes work."""
import json
import shlex
from client import ROOT, UNIT, REPORT, remote, save

CODE=r'''
import json,os,subprocess,time
from pathlib import Path
root=Path(ROOT);out=dict(utc=time.time(),root_exists=root.exists(),running=[],failures=[])
if (root/'controller-current.json').exists():
 current=json.loads((root/'controller-current.json').read_bytes());UNIT=current['unit'];out['controller_current']=current
t=subprocess.check_output(['systemctl','--user','show',UNIT+'.service','-p','LoadState','-p','ActiveState','-p','MainPID','-p','ControlGroup','-p','MemorySwapMax'],text=True)
out['service']=dict(s.split('=',1) for s in t.splitlines())
cg=out['service'].get('ControlGroup')
if cg and Path('/sys/fs/cgroup'+cg).exists():
 c=Path('/sys/fs/cgroup'+cg)
 out['cgroup']={n:(c/n).read_text().strip() for n in ['memory.current','memory.swap.max','memory.swap.current','cgroup.procs']}
for p in root.glob('cases/*/launch.json'):
 l=json.loads(p.read_bytes())
 for role in ('sim','producer'):
  e=l[role];d=Path('/proc')/str(e['pid'])
  try:
   fields=(d/'stat').read_text().rsplit(')',1)[1].split()
   a=dict(pid=e['pid'],start_ticks=int(fields[19]),command=(d/'cmdline').read_bytes().replace(bytes([0]),b' ').decode(),pgid=os.getpgid(e['pid']),sid=os.getsid(e['pid']),affinity=sorted(os.sched_getaffinity(e['pid'])))
   if all(a[k]==e[k] for k in e):
    a.update(role=role,case=p.parent.name,cpu_ticks=int(fields[11])+int(fields[12]));out['running'].append(a)
  except (FileNotFoundError,ProcessLookupError):pass
if (root/'state.json').exists():out['state']=json.loads((root/'state.json').read_bytes())
for p in root.glob('*failure*.json'):out['failures'].append(dict(name=p.name,data=json.loads(p.read_bytes())))
for p in root.glob('cases/*/failure.json'):out['failures'].append(dict(name=str(p.relative_to(root)),data=json.loads(p.read_bytes())))
print(json.dumps(out))
'''


def status():
    script='ROOT='+repr(ROOT)+';UNIT='+repr(UNIT)+'\n'+CODE
    return json.loads(remote('python3 -B -c '+shlex.quote(script),capture_output=True,timeout=40).stdout)


if __name__=='__main__':
    value=status();save(REPORT/'live-identity.json',value)
    save(REPORT/('live-identity-'+str(int(value['utc']))+'.json'),value)
    print(json.dumps(value,ensure_ascii=False))
