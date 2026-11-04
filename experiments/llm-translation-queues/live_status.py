"""Read-only live identity/resource check; never launches a simulator."""
import json,shlex
from client import remote,ROOT,UNIT,REPORT,save
code=r'''
import json,os,subprocess,time
from pathlib import Path
root=Path(ROOT);out=dict(utc=time.time(),root_exists=root.exists(),cases=[],failures=[])
text=subprocess.check_output(['systemctl','--user','show',UNIT+'.service','-p','LoadState','-p','ActiveState','-p','MainPID','-p','ControlGroup','-p','MemorySwapMax'],text=True)
out['service']=dict(s.split('=',1) for s in text.splitlines())
out['cpu_topology']=subprocess.check_output(['lscpu','-p=CPU,CORE,SOCKET,ONLINE'],text=True)
cg=out['service'].get('ControlGroup')
if cg and Path('/sys/fs/cgroup'+cg).exists():
 c=Path('/sys/fs/cgroup'+cg);out['cgroup']={n:(c/n).read_text().strip() for n in ['memory.current','memory.swap.max','memory.swap.current','cgroup.procs']}
for p in root.glob('*/launch.json'):
 l=json.loads(p.read_bytes());row=dict(case=p.parent.name,accepted=(p.parent/'accepted.json').exists(),processes=[])
 for role in ('sim','producer'):
  e=l[role];d=Path('/proc')/str(e['pid'])
  try:
   actual=dict(pid=e['pid'],start_ticks=int((d/'stat').read_text().rsplit(')',1)[1].split()[19]),command=(d/'cmdline').read_bytes().replace(bytes([0]),b' ').decode(),pgid=os.getpgid(e['pid']),sid=os.getsid(e['pid']),affinity=sorted(os.sched_getaffinity(e['pid'])))
   actual['matches']=all(actual[k]==e[k] for k in e)
   fields=(d/'stat').read_text().rsplit(')',1)[1].split();actual['cpu_ticks']=int(fields[11])+int(fields[12])
   if actual['matches']:
    actual['role']=role;row['processes'].append(actual)
  except (FileNotFoundError,ProcessLookupError):pass
 out['cases'].append(row)
for p in root.glob('*failure*.json'):out['failures'].append(dict(name=p.name,data=json.loads(p.read_bytes())))
if (root/'resources.jsonl').exists():
 with (root/'resources.jsonl').open('rb') as f:
  f.seek(max(0,f.seek(0,2)-10000));lines=f.read().splitlines()
 out['latest_resource']=json.loads(lines[-1])
print(json.dumps(out))
'''
def main():
 c='ROOT='+repr(ROOT)+';UNIT='+repr(UNIT)+'\n'+code
 out=json.loads(remote('python3 -B -c '+shlex.quote(c),capture_output=True,timeout=40).stdout)
 save(REPORT/'live-identity.json',out)
 save(REPORT/('live-identity-'+str(int(out['utc']))+'.json'),out)
 print(json.dumps({k:v for k,v in out.items() if k not in ('cpu_topology','cases')}))
 print(json.dumps({'accepted':sum(x['accepted'] for x in out['cases']),'running':[x for x in out['cases'] if x['processes']]}))
if __name__=='__main__':main()
