"""Read-only live identity/resource/progress snapshot with small bounded output."""
import json
from pathlib import Path
import time
from prepare import remote,write
OUT=Path('C:/pim_gemv/reports/four-route-resume-20261108-r2')
def main():
    code=r'''import pathlib,subprocess,json,os,hashlib,time
base='/home/xfy/projects/pim-gemv-stack-stage512-20260927/four-route-resume-20261108-r2'
specs={'pt5':('/dev/shm/pim-pt5-resume-20261108-r2','pim-pt5-resume-20261108-r2.service','3aee8d58efa701f584063215990ada518fd637178dae36777fc06557b82c4d18'),
'thirtytwo':(base+'/thirtytwo','pim-qwen32b-resume-20261108-r2.service','081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3'),
'full':('/dev/shm/pim-full-resume-20261108-r2','pim-full-resume-20261108-r2.service','2121e6a0ce48fa564413572dcdcec920ee484288bc76b591dc060acd8a95202a')}
result={'time':time.time(),'routes':{}}
for name,(root,unit,binary) in specs.items():
 p=subprocess.run(['systemctl','--user','show',unit,'-p','ActiveState','-p','MainPID','-p','InvocationID','-p','ControlGroup','-p','User','-p','LimitAS'],capture_output=True,text=True,check=True)
 u=dict(s.split('=',1) for s in p.stdout.splitlines());r=pathlib.Path(root);entry={'unit':u,'root_exists':r.exists(),'workers':[],'files':{}}
 for f in ['state.json','failure.json','active.json','completed.json','activation-window.json','pre-case.json','resource-current.json']:
  q=r/f
  if q.exists():
   assert q.stat().st_size<2*1024**2
   entry['files'][f]=json.loads(q.read_bytes())
 if u['MainPID']!='0':
  assert u['User']=='xfy' and u['ControlGroup']=='/user.slice/user-1001.slice/user@1001.service/app.slice/'+unit
  cg=pathlib.Path('/sys/fs/cgroup'+u['ControlGroup'])
  entry['limits']={n:(cg/n).read_text().strip() for n in ['memory.max','memory.high','memory.current','memory.swap.max','memory.swap.current']}
  assert entry['limits']['memory.swap.max']=='0' and entry['limits']['memory.swap.current']=='0'
  for pid in (cg/'cgroup.procs').read_text().split():
   d=pathlib.Path('/proc',pid)
   try:
    first=(d/'stat').read_text().rsplit(')',1)[1].split();cmd=(d/'cmdline').read_bytes().replace(bytes([0]),b' ').decode();second=(d/'stat').read_text().rsplit(')',1)[1].split()
    assert first[19]==second[19]
    st=(d/'status').read_text();exe=os.readlink(d/'exe')
    item=dict(pid=int(pid),start_ticks=int(second[19]),pgid=os.getpgid(int(pid)),sid=os.getsid(int(pid)),command=cmd,affinity=sorted(os.sched_getaffinity(int(pid))),cgroup=(d/'cgroup').read_text(),limits=(d/'limits').read_text(),cpu_ticks=int(second[11])+int(second[12]),exe=exe)
    item['rss']=int(st.split('VmRSS:')[1].split()[0])*1024 if 'VmRSS:' in st else 0
    item['swap']=int(st.split('VmSwap:')[1].split()[0])*1024 if 'VmSwap:' in st else 0
    assert item['swap']==0
    if 'memfd:' in exe:
     assert (d/'exe').stat().st_size<8*1024**2
     item['binary_sha256']=hashlib.sha256((d/'exe').read_bytes()).hexdigest();assert item['binary_sha256']==binary
    entry['workers'].append(item)
   except (FileNotFoundError,ProcessLookupError):pass
 result['routes'][name]=entry
result['available']=int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
v=os.statvfs(base);result['disk_free']=v.f_bavail*v.f_frsize
print(json.dumps(result))
'''
    value=remote(code)
    stamp=int(value['time']);write(OUT/'live'/f'server-{stamp}.json',value);write(OUT/'LIVE_SERVER.json',value)
    summary={name:dict(state=e['unit']['ActiveState'],workers=len(e['workers']),simulators=[dict(pid=p['pid'],ticks=p['cpu_ticks'],sha=p['binary_sha256']) for p in e['workers'] if 'binary_sha256' in p],
             current=e['files'].get('state.json',{}).get('current'),active=e['files'].get('state.json',{}).get('active'),failure=e['files'].get('failure.json')) for name,e in value['routes'].items()}
    print(json.dumps(dict(time=stamp,available_gib=value['available']/2**30,routes=summary),ensure_ascii=False))
if __name__=='__main__':main()
