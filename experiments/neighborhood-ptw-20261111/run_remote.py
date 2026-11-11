"""Bounded development-only compilation/protocol gates; no model traces."""
import hashlib,json,os,resource,shutil,signal,subprocess,sys,time
from pathlib import Path
root=Path(__file__).resolve().parent;reserve=32*1024**3
resource.setrlimit(resource.RLIMIT_CORE,(0,0));started=time.time();result=dict(started=started,scope='ChampSim research-MMU neighborhood protocol microtests; no O3/cache/32B performance claim',commands=[])
samples=[]
def save():(root/'result.json').write_text(json.dumps(result,indent=2)+'\n')
def guard():
 available=next(int(s.split()[1])*1024 for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:'))
 sample=dict(time=time.time(),mem_available=available,disk_free=shutil.disk_usage(root).free);samples.append(sample)
 if min(sample['mem_available'],sample['disk_free'])<reserve:raise RuntimeError('host reserve below 32GiB')
 if time.time()-started>900:raise TimeoutError('development deadline')
def limit_test():resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
def run(name,command,test=False):
 guard();row=dict(name=name,command=command,started=time.time());result['commands'].append(row)
 with (root/(name+'.log')).open('w') as f:
  child=subprocess.Popen(command,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,preexec_fn=limit_test if test else None)
  try:
   while child.poll() is None:guard();time.sleep(.5)
  except BaseException:
   os.killpg(child.pid,signal.SIGTERM);child.wait(timeout=10);raise
 row.update(finished=time.time(),returncode=child.returncode);save();assert child.returncode==0,(name,child.returncode)
try:
 guard();run('prepare',[sys.executable,'-B',str(root/'prepare_variant.py'),'--output',str(root/'variant')])
 run('configure',['cmake','-S',str(root/'variant'),'-B',str(root/'build'),'-DCMAKE_BUILD_TYPE=Release'])
 run('build',['cmake','--build',str(root/'build'),'-j2'])
 for levels in [4,5]:
  for target in (['reference_compat','compat','neighborhood'] if levels==4 else ['neighborhood']):run(target+str(levels),[str(root/'build'/(target+str(levels)))],True)
  if levels==4:assert (root/f'compat{levels}.log').read_bytes()==(root/f'reference_compat{levels}.log').read_bytes(),'disabled mode changed reference output'
 result['metrics']=[]
 for levels in [4,5]:
  for line in (root/f'neighborhood{levels}.log').read_text().splitlines():
   if line.startswith('METRIC\t'):
    _,name,value=line.split('\t');result['metrics'].append(dict(name=name,**json.loads(value)))
 result['accepted']=True
except BaseException as e:result.update(accepted=False,error=str(e))
result.update(finished=time.time(),resources=dict(samples=len(samples),minimum_mem_available=min(s['mem_available'] for s in samples),minimum_disk_free=min(s['disk_free'] for s in samples)))
save();print(json.dumps(result));raise SystemExit(0 if result['accepted'] else 1)
