"""Serial formal simulation will be separate from this bounded two-job build."""
import concurrent.futures, hashlib, json, os, pathlib, resource, shlex, shutil, signal, subprocess, time
ROOT=pathlib.Path(__file__).resolve().parent
BUILD=pathlib.Path('/dev/shm/pim-neighborhood-speedup-20261111-build-v1');BUILD.mkdir(exist_ok=False)
OLD=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage537-scale-pilot-v1/release')
started=time.time();result=dict(scope='ChampSim runner integration gates, not formal ROI',commands=[])
reserve=32*1024**3
def save():(ROOT/'build-result.json').write_text(json.dumps(result,indent=2)+'\n')
def guard():
 mem=int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
 assert min(mem,shutil.disk_usage(ROOT).free)>=reserve,'32GiB host reserve'
 assert time.time()-started<1800,'build/gate deadline'
def run(label,argv,cwd=OLD):
 guard();begin=time.time()
 with (ROOT/(label+'.log')).open('w') as log:
  child=subprocess.Popen(argv,cwd=cwd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  try:
   while child.poll() is None:
    guard();assert time.time()-begin<240,(label,'command timeout');time.sleep(.5)
  except BaseException:os.killpg(child.pid,signal.SIGTERM);child.wait(timeout=10);raise
 row=dict(name=label,argv=argv,returncode=child.returncode,seconds=time.time()-begin);result['commands'].append(row)
 assert child.returncode==0,(label,child.returncode)
 return row
try:
 guard();resource.setrlimit(resource.RLIMIT_CORE,(0,0));os.nice(10)
 mf=json.loads((ROOT/'source-manifest.json').read_text())
 for path,digest in mf['source_sha256'].items():assert hashlib.sha256((ROOT/'source'/path).read_bytes()).hexdigest()==digest,path
 commands=subprocess.check_output(['ninja','-C',str(OLD),'-t','commands','pim_ooo'],text=True).splitlines()
 (ROOT/'upstream-build-commands.json').write_text(json.dumps(commands,indent=2)+'\n')
 plans=[];objects={}
 old_mmu='/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage534-validation-r1/new-champsim/pim_mmu'
 old_native=str(OLD.parent/'source/native/champsim_stage3')
 for index,line in enumerate(commands):
  if ' -c ' not in line:continue
  argv=shlex.split(line);src=argv[argv.index('-c')+1];oldobj=argv[argv.index('-o')+1]
  obj=BUILD/(f'{index:02d}-'+pathlib.Path(src).stem+'.o')
  argv=[s.replace(old_mmu,str(ROOT/'source/native/mmu')).replace(old_native,str(ROOT/'source/native/champsim_stage3')) for s in argv]
  argv.insert(1,'-DPIM_PAGE_TABLE_LEVELS=4')
  for flag,value in [('-o',str(obj)),('-MT',str(obj)),('-MF',str(obj)+'.d')]:argv[argv.index(flag)+1]=value
  plans.append((f'compile-{index:02d}-{pathlib.Path(src).stem}',argv));objects[oldobj]=str(obj)
 template=next(argv for label,argv in plans if label.endswith('-mmu'))
 argv=template.copy();obj=BUILD/'neighborhood.o'
 for flag,value in [('-c',str(ROOT/'source/native/mmu/neighborhood.cc')),('-o',str(obj)),('-MT',str(obj)),('-MF',str(obj)+'.d')]:argv[argv.index(flag)+1]=value
 plans.append(('compile-neighborhood',argv))
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
  futures=[executor.submit(run,label,argv) for label,argv in plans]
  for future in futures:future.result()
 link=shlex.split(next(line for line in commands if ' -o pim_ooo ' in line)[5:-5]);flags=[];skip=False
 for arg in link[1:]:
  if skip:skip=False;continue
  if arg=='-o':skip=True;continue
  if arg in objects or arg=='libactual_champsim_core.a' or arg.startswith('-Wl,--dependency-file='):continue
  flags.append(arg)
 executable=ROOT/'pim_ooo';run('link',[link[0],*objects.values(),str(obj),*flags,'-o',str(executable)])
 result['binary']=dict(path=str(executable),bytes=executable.stat().st_size,sha256=hashlib.sha256(executable.read_bytes()).hexdigest())
 for name in ['self','layout-self','bounded-self']:run(name+'-test',[str(executable),'--'+name+'-test'])
 outputs=[]
 for mode in ['baseline','neighborhood']:
  folder=BUILD/('gate-'+mode);folder.mkdir()
  output=ROOT/('gate-'+mode+'.json')
  run('gate-'+mode,[str(executable),str(ROOT/(mode+'.json')),str(ROOT/'mmu4.cfg'),str(ROOT/'gate.jsonl.gz'),str(output)],folder)
  data=json.loads(output.read_text())['summary'];assert data['status']=='passed'
  assert data['mmu_final_occupancy']==[0]*5 and data['translation_requests']==data['translation_responses']
  assert data['data_requests']==data['data_responses'] and data['mmu_resources']['l1_mshrs']==8 and data['mmu_resources']['stlb_mshrs']==16
  assert data['neighborhood']['enabled']==(mode=='neighborhood')
  outputs.append(data)
 assert outputs[0]['retired']==outputs[1]['retired']
 assert outputs[0]['physical_layout']['layout_sha256']==outputs[1]['physical_layout']['layout_sha256']
 assert outputs[1]['neighborhood']['updates']>0,'feature was not exercised by real-trace gate'
 result.update(accepted=True,gate_cycles=[v['cycles'] for v in outputs],gate_neighborhood=outputs[1]['neighborhood'])
except BaseException as exc:result.update(accepted=False,error=repr(exc))
result.update(seconds=time.time()-started);save();print(json.dumps({k:v for k,v in result.items() if k!='commands'}));raise SystemExit(0 if result.get('accepted') else 1)
