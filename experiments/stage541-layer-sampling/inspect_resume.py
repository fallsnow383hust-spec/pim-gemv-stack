"""Read-only live inspection before any Stage541 continuation."""
import json
from pathlib import Path
from remote_access import call, REPORT

CODE = r'''
import hashlib,json,os,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1')
sys.path.insert(0,str(r))
from remote_common import identity, snapshot
out=dict(time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),exists=r.is_dir())
for name in ('state.json','active.json','archive-request.json','archive-ack.json','controller.py.launch.json'):
 p=r/name
 out[name]=json.loads(p.read_text()) if p.exists() else None
out['matching_processes']=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit() or int(p.name)==os.getpid():continue
 try:
  cmd=(p/'cmdline').read_bytes().decode(errors='replace')
  if str(r) in cmd or '/dev/shm/pim-stage542-science-20261030-v1' in cmd:
   out['matching_processes'].append(identity(int(p.name)))
 except (OSError,ValueError):pass
out['resources']=snapshot()
out['files']={}
for name in ('controller.py','remote_common.py','run_remote.py','stream_native.py','validate_case.py','pim_ooo-stream','smollm17-settings.json','qwen7b-settings.json'):
 p=r/name
 out['files'][name]=dict(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
s=json.loads((r/'qwen7b-settings.json').read_text())
p=Path(s['source']);st=p.stat()
out['qwen_source_stat']=dict(bytes=st.st_size,mtime_ns=st.st_mtime_ns,inode=st.st_ino,device=st.st_dev)
out['qwen_expected_stat']=s['source_identity']
out['run_directories']=sorted(p.name for p in (r/'runs').iterdir() if p.is_dir())
out['cache_files']=[dict(path=str(p.relative_to(r)),bytes=p.stat().st_size) for p in (r/'cache').rglob('*') if p.is_file()]
out['events_tail']=(r/'events.jsonl').read_text().splitlines()[-12:]
out['controller_log_tail']=(r/'controller.py.log').read_text().splitlines()[-25:]
print(json.dumps(out))
'''

if __name__ == '__main__':
    x = call(CODE)
    dest = REPORT / 'milestones' / ('resume-inspection-' + x['time'].replace('-', '').replace(':', '') + '.json')
    dest.write_text(json.dumps(x, indent=2) + '\n', encoding='utf-8')
    state = x['state.json']
    print(json.dumps(dict(time=x['time'],status=state['status'],completed=len(state['completed']),
                         current=state['current'],live=x['matching_processes'],resources=x['resources'],
                         source_stat_matches=x['qwen_source_stat']==x['qwen_expected_stat'],
                         cache_files=x['cache_files'],report=str(dest)),indent=2))
