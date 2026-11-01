"""Deploy a new host-only continuation wrapper; no prepare/build/old replay."""
import base64
import hashlib
import json
from pathlib import Path
from remote_access import call, REPORT, HERE
from resume_contract import remaining_jobs, remaining_budget


def main():
    inspection=json.loads(sorted((REPORT/'milestones').glob('resume-inspection-20261101T*.json'))[-1].read_text())
    state=inspection['state.json']
    settings={m:json.loads((REPORT/(m+'-settings.json')).read_text()) for m in ('smollm17','qwen7b')}
    old_state=REPORT/'evidence/state.json'
    assert json.loads(old_state.read_text())==state
    pending=remaining_jobs(settings,state,inspection['run_directories'])
    plan=dict(schema='stage541-resume-unrun-v1',created='2026-11-01',
        authorization='User asks why execution stopped and requests continued experiments; prior auto-continuation authorization persists.',
        pending_labels=pending,previous_state_sha256=hashlib.sha256(old_state.read_bytes()).hexdigest(),
        frozen_files=inspection['files'],budget=remaining_budget(state),
        resource_limits=dict(rss_plus_ram_gib=8,available_memory_gib=32,process_as_gib=12,
            ram_workspace_mib=512,single_cache_mib=384,local_new_traces_gib=8,
            process_swap_bytes=0,persistent_server_files=0,simulator_cpu=6,producer_cpu=2),
        changes=['Only host continuation scheduling, private MemorySwapMax=0, and local collector reliability.',
                 'No completed case replay, no model/hardware/ROI/layout/policy changes.',
                 'Prior failure snapshot/logs preserved before updating live state.',
                 '72-hour total controller-attempt runtime budget retains 89896 seconds already used; stopped downtime excluded.'])
    dest=REPORT/'milestones/resume-plan-20261101.json'
    dest.write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
    files={p.name:base64.b64encode(p.read_bytes()).decode() for p in [HERE/'resume_contract.py',HERE/'resume_controller.py',dest]}
    result=call(r'''
import base64,hashlib,json,os,subprocess,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1');x=json.load(sys.stdin)
assert r.is_dir() and not r.is_symlink()
state=json.loads((r/'state.json').read_text())
assert hashlib.sha256((r/'state.json').read_bytes()).hexdigest()==x['previous_state_sha256']
assert state['status']=='failed' and len(state['completed'])==74
for p in Path('/proc').iterdir():
 if not p.name.isdigit() or int(p.name)==os.getpid():continue
 try:
  cmd=(p/'cmdline').read_bytes().decode(errors='replace')
  assert str(r) not in cmd or not any(s in cmd for s in ('controller.py','stream_native.py','/runs/')),cmd
 except (FileNotFoundError,PermissionError):pass
for name in x['files']:
 assert name in ('resume_contract.py','resume_controller.py','resume-plan-20261101.json')
 assert not (r/name).exists(),str(r/name)
for name,encoded in x['files'].items():
 data=base64.b64decode(encoded);assert len(data)<1024**2
 (r/name).write_bytes(data)
unit='pim-stage541-resume-20261101'
argv=['systemd-run','--user','--unit='+unit,'--collect',
 '--property=MemorySwapMax=0','--property=RuntimeMaxSec='+str(int(x['remaining_seconds'])),
 '--property=TimeoutStopSec=15','--property=KillMode=control-group',
 '--property=WorkingDirectory='+str(r),'--property=StandardOutput=append:'+str(r/'resume-controller.log'),
 '--property=StandardError=inherit','python3','-B',str(r/'resume_controller.py')]
p=subprocess.run(argv,capture_output=True,text=True,timeout=20)
out=dict(time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),argv=argv,returncode=p.returncode,
 stdout=p.stdout,stderr=p.stderr,files={n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in x['files']})
for _ in range(50):
 if (r/'resume-controller.launch.json').exists():
  out['identity']=json.loads((r/'resume-controller.launch.json').read_text());break
 time.sleep(.1)
out['state']=json.loads((r/'state.json').read_text())
log=r/'resume-controller.log'
out['log_tail']=log.read_text()[-12000:] if log.exists() else ''
print(json.dumps(out))
''',dict(files=files,previous_state_sha256=plan['previous_state_sha256'],remaining_seconds=plan['budget']['remaining_seconds']))
    (REPORT/'resume-launch-20261101.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    for name,encoded in files.items():
        assert hashlib.sha256(base64.b64decode(encoded)).hexdigest()==result['files'][name]
    print(json.dumps(dict(returncode=result['returncode'],identity=result.get('identity'),
        status=result['state']['status'],current=result['state']['current'],
        formal=sum(not x['gate'] for x in result['state']['completed']),log_tail=result['log_tail'],
        remaining_hours=plan['budget']['remaining_seconds']/3600),indent=2))
    if result['returncode'] or not result.get('identity'):raise RuntimeError('no confirmed continuation controller; inspect retained launch evidence')


if __name__=='__main__':main()
