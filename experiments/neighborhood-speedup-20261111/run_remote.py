"""One 32B simulator at a time, preserving the existing dedicated host reserve."""
import hashlib,json,os,pathlib,resource,shutil,signal,subprocess,time,traceback,sys
ROOT=pathlib.Path(__file__).resolve().parent;GIB=1024**3;start=time.time();rows=[];samples=[]
result=dict(scope='original 32B layer-001/warm1, four levels, MSHR8/16; fresh matched baseline',cases=rows)
def read(name):return json.loads((ROOT/name).read_text())
def save(name,value):
 p=ROOT/name;t=p.with_suffix(p.suffix+'.writing');t.write_text(json.dumps(value,indent=2)+'\n');t.replace(p)
def sha(p):
 with pathlib.Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def identity(pid):
 p=pathlib.Path('/proc')/str(pid);stat=(p/'stat').read_text().rsplit(')',1)[1].split()
 return dict(pid=pid,start_ticks=int(stat[19]),pgid=os.getpgid(pid),sid=os.getsid(pid),command=(p/'cmdline').read_bytes().replace(bytes([0]),b' ').decode(),cgroup=(p/'cgroup').read_text())
def guard():
 mem=int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
 disk=shutil.disk_usage(ROOT).free
 cgroup=pathlib.Path('/sys/fs/cgroup')/pathlib.Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
 swap=int((cgroup/'memory.swap.current').read_text());assert (cgroup/'memory.swap.max').read_text().strip()=='0'
 sample=dict(time=time.time(),mem_available=mem,disk_free=disk,cgroup_memory=int((cgroup/'memory.current').read_text()),swap=swap)
 samples.append(sample)
 assert mem>=32*GIB and disk>=32*GIB and swap==0,'host reserve or swap guard'
 assert time.time()-start<14600,'paired campaign deadline'
 return sample
def validate(data,mode):
 s=data['summary'];m=s['measurement'];job=read('job.json')
 assert s['status']=='passed'
 assert s['instructions']==s['retired']==job['end']-job['warmup_begin']
 assert m['instructions']==m['retired']==job['end']-job['begin']==8094371
 assert m['pim_instructions']==m['pim_isa']['completed']==476160
 assert m['warmup_instructions']==job['begin']-job['warmup_begin']==19027196
 assert s['physical_layout']['layout_sha256']=='094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81'
 assert s['physical_layout']['data_pages']==15652692
 assert s['mmu_final_occupancy']==[0]*5
 assert s['mmu_resources']==dict(l1_mshrs=8,stlb_mshrs=16,pending_queue=4,walkers=4,page_table_levels=4)
 assert s['neighborhood']['enabled']==m['neighborhood']['enabled']==(mode=='neighborhood')
 for part in (s,m):
  assert part['translation_requests']==part['translation_responses'] and part['data_requests']==part['data_responses']
 assert m['prefetch']['issued']==0
 if mode=='neighborhood':assert m['neighborhood']['updates']>0 and m['neighborhood']['faults']==0
 else:assert m['neighborhood']['updates']==0
 return dict(cycles=m['cycles'],retired=m['retired'],pim=m['pim_instructions'],mmu=m['mmu'],neighborhood=m['neighborhood'],cycle_partition=m['cycle_partition'])
try:
 resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_AS,(128*GIB,128*GIB));os.nice(10)
 assert not (ROOT/'formal.once').exists();(ROOT/'formal.once').write_text(str(start))
 build=read('build-result.json');assert build['accepted']
 assert sha(ROOT/'pim_ooo')==build['binary']['sha256']
 modes=['baseline','neighborhood']
 if '--neighborhood-only' in sys.argv:
  retained=read('retained-baseline.json');assert retained['accepted'] and retained['name']=='baseline'
  assert retained['binary_sha256']==build['binary']['sha256']
  assert sha(ROOT/'formal-baseline/output.json')==retained['output_sha256']
  rows.append(retained);modes=['neighborhood'];result['retained_baseline']=True
 receipt=read('input-receipt.json');cache=pathlib.Path('/dev/shm/pim-neighborhood-speedup-20261111/layer001-warm1.jsonl.gz')
 assert cache.stat().st_size==receipt['compressed_bytes']
 assert sha(cache)==receipt['compressed_sha256']
 off,on=read('baseline.json'),read('neighborhood.json');off['neighborhood']['enabled']=True;assert off==on
 guard();assert samples[-1]['mem_available']>=50*GIB,'original 32B admission reserve'
 assert samples[-1]['disk_free']>=33*GIB,'need 1GiB headroom above the fixed 32GiB runtime disk reserve'
 for mode in modes:
  guard();folder=ROOT/('formal-'+mode);folder.mkdir(exist_ok=False)
  argv=['taskset','-c','6',str(ROOT/'pim_ooo'),str(ROOT/(mode+'.json')),str(ROOT/'mmu4.cfg'),str(cache),str(folder/'output.json')]
  env=dict(os.environ,PIM_HOST_INSTRUCTION_LIMIT='27121567',PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
  row=dict(name=mode,started=time.time(),command=argv,binary_sha256=build['binary']['sha256']);rows.append(row)
  with (folder/'sim.log').open('x') as log:
   child=subprocess.Popen(argv,cwd=folder,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
   ident=identity(child.pid);save('formal-state.json',dict(status='running',case=mode,pid=child.pid,identity=ident,started=row['started']))
   save('formal-result.json',result);peak_rss=0
   try:
    while child.poll() is None:
     guard()
     try:
      status=pathlib.Path('/proc',str(child.pid),'status').read_text();rss=int(status.split('VmRSS:')[1].split()[0])*1024;peak_rss=max(peak_rss,rss)
     except (OSError,IndexError):pass
     assert time.time()-row['started']<7200,'original 32B per-case deadline'
     time.sleep(.5)
   except BaseException:
    if child.poll() is None and identity(child.pid)['start_ticks']==ident['start_ticks']:
     os.killpg(child.pid,signal.SIGTERM);child.wait(timeout=15)
    row.update(interrupted=True,returncode=child.returncode,seconds=time.time()-row['started'],peak_rss=peak_rss)
    raise
  row.update(returncode=child.returncode,seconds=time.time()-row['started'],peak_rss=peak_rss)
  assert child.returncode==0,(mode,child.returncode)
  row['metrics']=validate(json.loads((folder/'output.json').read_text()),mode)
  row['output_sha256']=sha(folder/'output.json');row['accepted']=True;save('formal-result.json',result)
 b,n=rows;bc,nc=b['metrics']['cycles'],n['metrics']['cycles']
 result.update(accepted=True,speedup=bc/nc,cycle_reduction_fraction=(bc-nc)/bc,baseline_cycles=bc,neighborhood_cycles=nc)
except BaseException as exc:
 result.update(accepted=False,error=repr(exc),traceback=traceback.format_exc())
result.update(seconds=time.time()-start,resources=dict(samples=len(samples),minimum_mem_available=min((s['mem_available'] for s in samples),default=None),minimum_disk_free=min((s['disk_free'] for s in samples),default=None),maximum_cgroup_memory=max((s['cgroup_memory'] for s in samples),default=None)))
save('resources.json',samples);save('formal-result.json',result);save('formal-state.json',dict(status='completed' if result.get('accepted') else 'failed',time=time.time(),error=result.get('error')))
print(json.dumps({k:v for k,v in result.items() if k!='cases'}));raise SystemExit(0 if result.get('accepted') else 1)
