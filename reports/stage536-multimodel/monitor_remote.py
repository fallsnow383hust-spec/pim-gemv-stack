"""Read-only Stage536 snapshot; stream via SSH stdin, never start a campaign."""
import sys,json,os,shlex
from pathlib import Path
sys.dont_write_bytecode=True
base=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927');sys.path.insert(0,str(base/'stage536-multimodel-v1-driver-source'))
import campaign
def read(p):
 if not p.exists():return None
 if p.stat().st_size>2*1024*1024:return {'oversize_bytes':p.stat().st_size}
 return json.loads(p.read_text())
def tail(p):
 if not p.exists():return []
 with p.open('rb') as f:
  f.seek(max(0,p.stat().st_size-8192));return f.read().decode(errors='replace').splitlines()[-6:]
def identity(row):
 if not row:return None
 pid=int(row['pid']);p=Path('/proc')/str(pid)
 if not p.exists():return {'live':False,'pid':pid}
 try:
  stat=p.joinpath('stat').read_text().split(') ',1)[1].split();cmd=p.joinpath('cmdline').read_bytes().decode().rstrip('\0').split('\0');expected=row.get('command',row.get('cmd',[]))
  if isinstance(expected,str):expected=shlex.split(expected)
  if expected and Path(expected[0]).name=='taskset':expected=expected[3:]
  exact=cmd==expected; matched=exact; transition=None
  if not exact and len(expected)==5 and expected[:4]==['bash','-c','exec gzip -6 -n < "$1"','stage536'] and cmd==['gzip','-6','-n']:
   import shutil
   stdin=os.readlink(p/'fd/0');stdout=os.readlink(p/'fd/1');exe=os.readlink(p/'exe')
   fifo=Path(expected[4])
   matched=fifo.name=='native.fifo' and fifo.is_relative_to(base) and stdin==str(fifo) and stdout==str(fifo.parent/'native.jsonl.gz') and Path(exe).resolve()==Path(shutil.which('gzip')).resolve()
   transition=dict(kind='frozen bash exec gzip command',stdin=stdin,stdout=stdout,executable=exe,verified=matched)
  return dict(live=stat[0]!='Z',pid=pid,ticks_match=str(row['start_ticks'])==stat[19],command_match=matched,exact_argv_match=exact,exec_transition=transition,group_match=os.getpgid(pid)==int(row.get('pgid',pid)),sid_match=os.getsid(pid)==int(row.get('sid',pid)),command=cmd,recorded_command=row.get('command'),start_ticks=stat[19])
 except FileNotFoundError:return {'live':False,'pid':pid}
d={'at':campaign.stamp(),'resources':campaign.guard.resources(base),'campaigns':{}}
for n in ('stage536-smollm17-pilot-v1','stage536-qwen-large-pilot-v1'):
 root=base/n;launch=read(root/'launch.json');ident=identity(launch)
 c={'state':read(root/'state.json'),'launch':launch,'live_identity':ident,'events_tail':tail(root/'events.jsonl'),'replays':{},'models':{},'controller_logs':{p.name:tail(p) for p in root.glob('*.log')}}
 c['usage_bytes']=campaign.guard.process_rss(launch['pid']) if ident and ident.get('live') and ident.get('ticks_match') else None
 for f in ('resources-current.json','combined-resources.json','results.json'):
  if (root/f).exists():c[f]=read(root/f)
 for name in read(root/'manifest.json')['models']:
  model=root/name;info={}
  for rel in ('capture/capture-check.json','capture/validation.json','validation.json','results.json','layout-identity.json'):
   p=model/rel
   if p.exists():info[rel]=read(p)
  info['capture_processes']={}
  for proc in list((model/'capture').glob('*.process.json'))+list((model/'capture/reference').glob('*.process.json')):
   info['capture_processes'][str(proc.relative_to(model))]={'identity':identity(read(proc)),'log_tail':tail(proc.with_name(proc.name.replace('.process.json','.log')))}
  info['capture_file_metadata']={str(p.relative_to(model)):dict(bytes=p.stat().st_size,mtime_ns=p.stat().st_mtime_ns) for p in (model/'capture/native.jsonl.gz',model/'capture/mixed-v12.jsonl.gz') if p.exists()}
  c['models'][name]=info
  for folder in sorted((model/'replays').glob('*')):
   if not folder.is_dir():continue
   r={'log_tail':tail(folder/(name+'-replay-'+folder.name+'.log'))}
   process=folder/(name+'-replay-'+folder.name+'.process.json')
   if process.exists():r['identity']=identity(read(process))
   for f in ('validation.json','results.json'):
    if (folder/f).exists():r[f]=read(folder/f)
   c['replays'][name+'/'+folder.name]=r
 d['campaigns'][n]=c
print(json.dumps(d))
