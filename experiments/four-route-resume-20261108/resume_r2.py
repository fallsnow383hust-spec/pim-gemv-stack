"""Prepare a fresh user-service continuation, retaining every accepted result."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from prepare import REPO,SOURCE,SSH,remote,read,write,sha,replace

OLD=REPO/'reports/four-route-resume-20261108'
OUT=REPO/'reports/four-route-resume-20261108-r2'
REMOTE='/home/xfy/projects/pim-gemv-stack-stage512-20260927/four-route-resume-20261108-r2'
CG='/user.slice/user-1001.slice/user@1001.service/app.slice/'
MAPPING={
 'reports/four-route-resume-20261108':'reports/four-route-resume-20261108-r2',
 'four-route-resume-20261108-v1':'four-route-resume-20261108-r2',
 '/dev/shm/pim-pt5-resume-20261108-v1':'/dev/shm/pim-pt5-resume-20261108-r2',
 '/dev/shm/pim-full-resume-20261108-v1':'/dev/shm/pim-full-resume-20261108-r2',
 'pim-pt5-resume-20261108.service':'pim-pt5-resume-20261108-r2.service',
 'pim-qwen32b-resume-20261108.service':'pim-qwen32b-resume-20261108-r2.service',
 'pim-full-resume-20261108.service':'pim-full-resume-20261108-r2.service',
 "UNIT='pim-full-resume-20261108'":"UNIT='pim-full-resume-20261108-r2'",
}
def mapped(data):
    for a,b in MAPPING.items():data=data.replace(a,b)
    return data
def copy_runtime(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    if src.suffix in ('.py','.json','.cfg'):
        write(dst,mapped(src.read_text('utf8')))
    else:dst.write_bytes(src.read_bytes())
def prepare():
    OUT.mkdir(exist_ok=False)
    # Do not carry any once/failure/activation markers into a new attempt.
    for route,manifest_name in [('thirtytwo','manifest.json'),('pt5','runtime-manifest.json')]:
        plan=read(OLD/route/manifest_name)
        for name in plan['files']:
            assert sha(OLD/route/name)==plan['files'][name],name
            copy_runtime(OLD/route/name,OUT/route/name)
        copy_runtime(OLD/route/manifest_name,OUT/route/manifest_name)
    for p in (OLD/'full/bundle').iterdir():
        if p.is_file():copy_runtime(p,OUT/'full/bundle'/p.name)
    for name in ['client.py','common.py','live_status.py','collector_new.py','resource-policy.json']:
        copy_runtime(OLD/'full'/name,OUT/'full'/name)
    copy_runtime(OLD/'pt5/collector.py',OUT/'pt5/collector.py')
    copy_runtime(OLD/'pt5/build-5-link-fix/pim_ooo',OUT/'pt5/build-5-link-fix/pim_ooo')
    for name in ['owner.py','auth.py','server_start.py']:
        write(OUT/name,mapped((SOURCE/name).read_text('utf8')))

    # Preserve both existing acceptance directories byte-for-byte; never re-audit.
    kept=[]
    for p in sorted((OLD/'pt5/accepted').glob('*/acceptance.json')):
        assert p.parent.name in ('smollm17-layer-001-w1-baseline','smollm17-layer-001-w1-pim_l1')
        shutil.copytree(p.parent,OUT/'pt5/accepted'/p.parent.name)
        kept.append(p.parent.name)
    assert len(kept)==2
    alljobs=read(OUT/'pt5/jobs.json');jobs=[j for j in alljobs if j['label'] not in kept]
    assert len(jobs)==166 and len({j['label'] for j in jobs})==166
    write(OUT/'pt5/jobs.json',jobs);write(OUT/'pt5/carried.json',dict(labels=kept,source=str(OLD/'pt5/accepted')))
    base=read(OUT/'pt5/accepted/smollm17-layer-001-w1-baseline/acceptance.json')
    write(OUT/'pt5/pairs/smollm17-layer-001-w1.json',dict(label=kept[0],layout_sha256=base['metrics']['layout_sha256'],cycles=base['metrics']['cycles'],input_sha256=base['input_sha256']))
    p=OUT/'pt5/controller.py';s=p.read_text('utf8');s=replace(s,'    completed=[]',"    completed=list(read(ROOT/'carried.json')['labels'])");write(p,s)
    p=OUT/'pt5/runtime.py';s=p.read_text('utf8').replace("'system.slice/pim-pt5-resume-20261108-r2.service'",repr(CG.lstrip('/')+'pim-pt5-resume-20261108-r2.service'));write(p,s)
    plan=read(OUT/'pt5/manifest.json');plan.update(retained=2,remaining=166,service_scope='user',prior_attempt=str(OLD),original_deadline=1794291038.9971867);write(OUT/'pt5/manifest.json',plan)

    # Same scientific binary/config, different service namespace and exact cgroup.
    p=OUT/'thirtytwo/common.py';write(p,p.read_text('utf8').replace('PORT = 17742','PORT = 17743'))
    p=OUT/'thirtytwo/controller.py';s=p.read_text('utf8')
    s=replace(s,"['systemctl', 'show', UNIT]","['systemctl', '--user', 'show', UNIT]")
    s=s.replace("'/system.slice/' + UNIT",repr(CG)+' + UNIT')
    old_window=read(OLD/'failure-20261108-1301/server-exit.json')['files']['thirtytwo/activation-window.json']
    baseline_deadline=old_window['baseline_deadline_utc']
    s=replace(s,'replay.END_MONO=min(overall_deadline_monotonic,start+7200)',f'replay.END_MONO=min(overall_deadline_monotonic,time.monotonic()+{baseline_deadline!r}-time.time())')
    write(p,s)
    p=OUT/'thirtytwo/replay_base.py';s=p.read_text('utf8');s=replace(s,"and 'system.slice' in str(cg)","and str(cg)=="+repr('/sys/fs/cgroup'+CG+'pim-qwen32b-resume-20261108-r2.service'));write(p,s)
    # A baseline result is not an Oracle paired effect.
    p=OUT/'thirtytwo/collect.py';s=p.read_text('utf8')
    needle="    save(d/'observer-coverage.json',coverage)"
    s=replace(s,needle,"    if job['case']=='baseline':coverage['paired_effect']=dict(state='baseline_only',limit='No paired speedup or numerical certification')\n"+needle)
    write(p,s)

    p=OUT/'owner.py';s=p.read_text('utf8')
    s=s.replace("['systemctl','show',w['unit']", "['systemctl','--user','show',w['unit']")
    s=s.replace("['systemctl','show',name", "['systemctl','--user','show',name")
    s=s.replace("'/system.slice/'+w['unit']",repr(CG)+"+w['unit']")
    write(p,s)
    for p in [OUT/'full/collector_new.py',OUT/'full/live_status.py']:
        s=p.read_text('utf8').replace("['systemctl','show'","['systemctl','--user','show'");write(p,s)
    # Regenerate hashes after only orchestration/path changes.
    for route,manifest_name in [('thirtytwo','manifest.json'),('pt5','runtime-manifest.json')]:
        plan=read(OUT/route/manifest_name)
        if route=='pt5':
            plan['files']['carried.json']='';plan['files']['pairs/smollm17-layer-001-w1.json']=''
        plan['files']={n:sha(OUT/route/n) for n in plan['files']};write(OUT/route/manifest_name,plan)
    full=read(OUT/'full/bundle/manifest.json');full['unit']='pim-full-resume-20261108-r2.service'
    full['files']={n:sha(OUT/'full/bundle'/n) for n in full['files']};write(OUT/'full/bundle/manifest.json',full);write(OUT/'full/manifest.json',full)

    p=OUT/'server_start.py';s=p.read_text('utf8')
    s=replace(s,"['systemctl','show',name,", "['systemctl',*(['--user'] if name in UNITS.values() else []),'show',name,")
    s=replace(s,"    subprocess.run(['sudo','-v'],check=True)\n",'')
    s=replace(s,"cmd=['sudo','-n','systemd-run',", "cmd=['systemd-run','--user',")
    s=s.replace("'/system.slice/'+UNITS[name]",repr(CG)+"+UNITS[name]")
    # Verify the immediately prior system services as well, not just old campaigns.
    s=replace(s,"'pim-qwen32b-oracle-20261107.service','pim-qwen32b-retry-20261106.service','pim-pt5-oracle-20261107.service']:","'pim-qwen32b-oracle-20261107.service','pim-qwen32b-retry-20261106.service','pim-pt5-oracle-20261107.service',\n                  'pim-pt5-resume-20261108.service','pim-qwen32b-resume-20261108.service','pim-full-resume-20261108.service']:")
    write(p,s)
    write(OUT/'launch.py',(SOURCE/'launch_r2.py').read_text('utf8'))
    write(OUT/'.gitignore','**/replay-session.key\n**/*.log\n**/*.bin*\n**/experiment\n**/pim_ooo\n')
    write(OUT/'.gitattributes','* -text\n')
    proof=dict(time=time.time(),prior_attempt=str(OLD),kept_pt5=kept,pending=[1,45,33,166],
        baseline_deadline=baseline_deadline,oracle_deadline=1794195779.697194,pt5_deadline=1794291038.9971867,
        service_scope='user systemd, uid xfy',expected_cgroup_prefix=CG,resource_limits_changed=False,
        binaries=dict(pt5=sha(OUT/'pt5/build-5-link-fix/pim_ooo'),full=sha(OUT/'full/bundle/experiment')))
    write(OUT/'PLAN.json',proof)
    check()

def check():
    for p in OUT.rglob('*.py'):compile(p.read_bytes(),str(p),'exec')
    for route in ('pt5','thirtytwo'):
        name='runtime-manifest.json' if route=='pt5' else 'manifest.json';m=read(OUT/route/name)
        assert all(sha(OUT/route/n)==h for n,h in m['files'].items())
    for p in (OLD/'pt5/accepted').rglob('*'):
        if p.is_file():assert p.read_bytes()==(OUT/'pt5/accepted'/p.relative_to(OLD/'pt5/accepted')).read_bytes()
    for script in ['pt5/collector.py','full/collector_new.py','thirtytwo/send.py']:
        code='import runpy,sys;from pathlib import Path;p=Path(sys.argv[1]);sys.path.insert(0,str(p.parent));runpy.run_path(str(p),run_name="preflight")'
        r=subprocess.run([sys.executable,'-B','-X','utf8','-c',code,str(OUT/script)],capture_output=True,text=True,encoding='utf8',timeout=30)
        assert r.returncode==0,r.stderr
    assert read(OUT/'thirtytwo/jobs.json')==read(OLD/'thirtytwo/jobs.json')
    original={j['label']:j for j in read(OLD/'pt5/jobs.json')}
    assert all(j==original[j['label']] for j in read(OUT/'pt5/jobs.json'))
    write(OUT/'VALIDATION.json',dict(time=time.time(),passed=True,actual_entry_imports=3,retained_pt5_receipts_byte_identical=2,formal_started=0))
    print(json.dumps(read(OUT/'PLAN.json')))
if __name__=='__main__':
    if sys.argv[1:]==['check']:check()
    else:prepare()
