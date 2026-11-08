"""Prepare isolated continuations; no old results, attempts, or inputs are overwritten."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

REPO = Path('C:/pim_gemv')
OUT = REPO/'reports/four-route-resume-20261108'
SOURCE = Path(__file__).resolve().parent
BASE = '/home/xfy/projects/pim-gemv-stack-stage512-20260927/'
REMOTE = BASE+'four-route-resume-20261108-v1'
SSH = ['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','pim-server']

def read(p): return json.loads(Path(p).read_bytes())
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    if not isinstance(v,str):v=json.dumps(v,ensure_ascii=False,indent=2)+'\n'
    p.write_text(v,encoding='utf8',newline='\n')
def replace(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b)
def remote(code,timeout=60):
    p=subprocess.run(SSH+['python3','-B','-'],input=code.encode(),capture_output=True,timeout=timeout,creationflags=0x08000000)
    if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[-3000:])
    return json.loads(p.stdout)

def inventory():
    old=REPO/'reports/qwen32b-oracle-20261107'
    oracle=read(old/'jobs.json')
    accepted={p.parent.name:read(p) for p in (old/'accepted').glob('*/acceptance.json')}
    assert len(accepted)==21 and all(r['status']=='accepted' for r in accepted.values())
    pending=[j for j in oracle if j['name'] not in accepted]
    assert len(pending)==45
    full=REPO/'reports/llm-full-matrix-20261104'
    oldplan=read(full/'resume-20261105/manifest.json')
    kept={p.stem:p for p in (full/'accepted').glob('*.json')}
    kept.update({p.stem:p for p in (full/'resume-20261105/accepted').glob('*.json')})
    assert len(kept)==21
    todo=[c for c in oldplan['campaign_cases'] if '-'.join(c) not in kept]
    assert len(todo)==33
    baseline=next(j for j in read(REPO/'reports/qwen32b-replay-20261104/jobs.json') if j['name']=='head_tail-warm4')
    sources={}
    for m in ('smollm17','qwen7b'):
        s=oldplan['models'][m];sources[m]=dict(path=s['source'],identity=s['source_identity'])
    parts=read(old/'settings.json')['local_parts']
    for p in parts:
        stat=Path(p['path']).stat()
        assert stat.st_size==p['size'] and stat.st_mtime_ns==p['mtime_ns']
    result=dict(user_authorization='四条路线都继续，保留已通过结果、接续未完成项',created=time.time(),
        baseline=dict(retained=13,pending=[baseline['name']]),oracle=dict(retained=21,pending=[j['name'] for j in pending]),
        full=dict(retained=21,pending=['-'.join(c) for c in todo]),
        pt5=dict(retained=0,pending=168,prior_remote_tmpfs_missing=True,prior_execution_outcome='unknown; no accepted local outputs'),
        inputs_stat_only=dict(local_parts=len(parts),local_bytes=sum(p['size'] for p in parts),server=sources),
        retry='one new attempt per unaccepted case; no automatic retry inside this continuation')
    write(OUT/'inventory.json',result)
    return baseline,pending,kept,todo

def preflight():
    inv=read(OUT/'inventory.json')
    code='''import json,os,pathlib,subprocess,time,hashlib
base=pathlib.Path(BASE)
sources=SOURCES
out=dict(time=time.time(),sources={},workers=[],units={},binaries={})
for name,v in sources.items():
 s=pathlib.Path(v['path']).stat();actual=dict(bytes=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)
 assert actual==v['identity'],(name,actual)
 out['sources'][name]=actual
for unit in ['pim-pt5-oracle-20261107.service','pim-qwen32b-oracle-20261107.service','pim-qwen32b-retry-20261106.service']:
 p=subprocess.run(['systemctl','show',unit,'-p','ActiveState','-p','MainPID','-p','ControlGroup','-p','InvocationID'],capture_output=True,text=True)
 assert p.returncode==0
 u=dict(s.split('=',1) for s in p.stdout.splitlines() if '=' in s);out['units'][unit]=u
 assert u['MainPID']=='0' and u['ActiveState'] in ('inactive','failed')
for p in pathlib.Path('/proc').iterdir():
 if not p.name.isdigit() or int(p.name) in (os.getpid(),os.getppid()):continue
 try:
  argv=(p/'cmdline').read_bytes().split(bytes([0]));exe=os.readlink(p/'exe')
  if any(any(t in a for t in (b'qwen32b-',b'pt5-oracle',b'llm-full-matrix',b'four-route-resume')) and a.startswith(b'/') for a in argv) or '/memfd:' in exe or 'pim_ooo' in exe:
   out['workers'].append(dict(pid=int(p.name),argv=[a.decode(errors='replace') for a in argv],stat=(p/'stat').read_text(),cgroup=(p/'cgroup').read_text()))
 except (FileNotFoundError,PermissionError,ProcessLookupError):pass
assert not out['workers'],out['workers']
for name in ['experiment','stock','gate.jsonl.gz']:
 p=base/'qwen32b-replay-20261104-v1'/name;assert p.stat().st_size<32*1024**2
 out['binaries'][name]=dict(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
out['available']=int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
d=os.statvfs(base);out['disk_free']=d.f_bavail*d.f_frsize
out['pt5_root_exists']=pathlib.Path('/dev/shm/pim-pt5-oracle-20261107-v1').exists()
out['sudo_noninteractive_available']=subprocess.run(['sudo','-n','-v'],capture_output=True).returncode==0
assert out['available']>=50*1024**3 and out['disk_free']>=32*1024**3
print(json.dumps(out))
'''.replace('BASE',repr(BASE)).replace('SOURCES',repr(inv['inputs_stat_only']['server']))
    result=remote(code);write(OUT/'preflight.json',result)
    assert result['binaries']['experiment']['sha256']=='081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3'
    print(json.dumps(dict(status='preflight_passed',available_gib=result['available']/2**30,sudo_ready=result['sudo_noninteractive_available'])))

def pt5():
    old=REPO/'reports/pt5-oracle-20261107';dest=OUT/'pt5'
    root='/dev/shm/pim-pt5-resume-20261108-v1';unit='pim-pt5-resume-20261108.service'
    dest.mkdir(exist_ok=False)
    names=['runtime.py','controller.py','collector.py','validate.py','validate_base.py','stream_native.py','jobs.json','manifest.json',
           'smollm17-settings.json','qwen7b-settings.json','mmu4.cfg','mmu5.cfg','synthetic.jsonl','frozen-build.json','source-manifest.json']
    for n in names:
        data=(old/n).read_text('utf8').replace('/dev/shm/pim-pt5-oracle-20261107-v1',root).replace('pim-pt5-oracle-20261107.service',unit)
        write(dest/n,data)
    for p in (old/'source').rglob('*'):
        if p.is_file():
            target=dest/p.relative_to(old);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    for n in ('build_remote.py','small_gates.py'):
        write(dest/n,(REPO/'experiments/pt5-oracle-20261107'/n).read_text('utf8').replace('/dev/shm/pim-pt5-oracle-20261107-v1',root))
    s=(dest/'controller.py').read_text('utf8')
    s=replace(s,'started=time.time();deadline=started+72*3600','started=time.time();deadline=1794291038.9971867\n    assert started<deadline, "original five-level deadline expired"')
    # The user now authorizes overlap. Old service still must be quiet; the new
    # 32B namespace is independent and remains subject to host-wide guards.
    s=replace(s,"assert all(s['available']>=50*GIB for s in rows),'insufficient starting headroom'", "assert all(s['available']>=50*GIB for s in rows),'insufficient starting headroom'")
    write(dest/'controller.py',s)
    plan=read(dest/'manifest.json');plan.update(status='continuation_prepared_not_started',previous_attempt=str(old),original_deadline=1794291038.9971867)
    write(dest/'manifest.json',plan)
    write(dest/'runtime-manifest.json',dict(schema='pt5-resume-runtime-v1',binary_sha256=None,files={}))
    print('PT5 preparation: 168 unchanged cases; rebuild required; original deadline preserved')

def full(kept,todo):
    old=REPO/'reports/llm-full-matrix-20261104/resume-20261105';dest=OUT/'full';bundle=dest/'bundle'
    bundle.mkdir(parents=True,exist_ok=False)
    plan=read(old/'manifest.json');files={}
    for n in plan['files']:
        if n.endswith('-carried.json'):continue
        p=old/'bundle'/n;assert sha(p)==plan['files'][n],n
        files[n]=p.read_bytes()
    for tag,p in kept.items():files[tag+'-carried.json']=p.read_bytes()
    run=files['run.py'].decode()
    run=replace(run,'sc,pc=8+lane*2,9+lane*2','sc,pc=10+lane*2,11+lane*2')
    run=replace(run,'assert os.sched_getaffinity(0)==set(range(8,24))','assert os.sched_getaffinity(0)=={10,11}')
    run=replace(run,"assert PLAN['deadline_utc']==PLAN['recovery']['first_started_utc']+72*3600 and time.time()<PLAN['deadline_utc']", "assert PLAN['deadline_utc']==PLAN['recovery']['first_started_utc']+72*3600 and time.time()<PLAN['deadline_utc']")
    run=replace(run,"==51\n", "==33\n")
    run=replace(run,"len(PLAN['carried_cases'])==3", "len(PLAN['carried_cases'])==21")
    run=replace(run,'with ThreadPoolExecutor(max_workers=8) as pool:', 'with ThreadPoolExecutor(max_workers=1) as pool:')
    run=replace(run,'for n in range(8)]','for n in range(1)]')
    run=replace(run,"            snapshot()\n            if (ROOT/'stop-request.json')", "            snapshot()\n            alive=ROOT/'collector-alive.json'\n            assert alive.exists() and time.time()-read(alive)['time']<1800, 'collector absent 30 minutes'\n            if (ROOT/'stop-request.json')")
    files['run.py']=run.encode()
    plan.update(root='/dev/shm/pim-full-resume-20261108-v1',unit='pim-full-resume-20261108.service',cases=todo,
                carried_cases=[tag.split('-',1) for tag in sorted(kept)],lanes=1,deadline_utc=None,
                log_name='2026-11-08-four-route-resume.md')
    plan['recovery'].update(first_started_utc=None,previously_accepted={tag:dict(receipt=str(p.relative_to(REPO)),sha256=sha(p)) for tag,p in kept.items()},
                            one_attempt_exceptions=['-'.join(c) for c in todo],scope='explicit 2026-11-08 continuation; old deadline and attempts retained')
    for n,b in files.items():(bundle/n).write_bytes(b)
    plan['files']={n:sha(bundle/n) for n in files}
    write(bundle/'manifest.json',plan);write(dest/'manifest.json',plan)
    write(dest/'resource-policy.json',plan['resource_policy'])
    for n in ('client.py','common.py','live_status.py'):
        text=(REPO/'experiments/llm-full-matrix-20261104'/n).read_text('utf8')
        write(dest/n,text)
    print('Full-model preparation: 21 retained; 33 pending; one lane within old 24 GiB cap')

def thirtytwo(baseline,pending):
    old=REPO/'reports/qwen32b-oracle-20261107';dest=OUT/'thirtytwo';dest.mkdir(exist_ok=False)
    unit='pim-qwen32b-resume-20261108.service';root=REMOTE+'/thirtytwo'
    manifest=read(old/'manifest.json')
    for n,h in manifest['files'].items():
        assert sha(old/n)==h,n
        data=(old/n).read_bytes()
        if n.endswith('.py'):
            data=data.decode().replace('qwen32b-oracle-20261107-v1','four-route-resume-20261108-v1/thirtytwo').replace('pim-qwen32b-oracle-20261107.service',unit).replace('reports/qwen32b-oracle-20261107','reports/four-route-resume-20261108/thirtytwo').replace('17741','17742').encode()
        (dest/n).write_bytes(data)
    common=(dest/'common.py').read_text('utf8')
    common=replace(common,"CASES = {", "CASES = {\n    'baseline': {},")
    common=replace(common,"    assert case in CASES\n", "    assert case in CASES\n    if case=='baseline':return\n")
    common=replace(common,"m['jobs'] == 66", "m['jobs'] == 46")
    common=replace(common,"    c['scope'] = '32B paired Oracle ROI; same frozen 64GiB layout and windows; no prefetch'", "    if case!='baseline':c['scope'] = '32B paired Oracle ROI; same frozen 64GiB layout and windows; no prefetch'")
    write(dest/'common.py',common)
    basejob=copy.deepcopy(baseline);basejob.update(baseline=baseline['name'],case='baseline')
    jobs=[basejob,*pending];write(dest/'jobs.json',jobs)
    index=read(dest/'baseline-index.json');index[baseline['name']]=dict(job=baseline)
    write(dest/'baseline-index.json',index)
    sender=(dest/'send.py').read_text('utf8')
    sender=replace(sender,"            assert h.hexdigest()==baseline['normalized_plain_sha256'], 'normalized input differs from accepted baseline'", "            if job['case']!='baseline':assert h.hexdigest()==baseline['normalized_plain_sha256'], 'normalized input differs from accepted baseline'")
    sender=sender.replace('len(done)<66','len(done)<46').replace('planned=66','planned=46')
    # Wait for resource admission; do not connect a sender to an unready case.
    sender=replace(sender,'        a=send(settings,job,deadline);done.append(a)', "        while True:\n            status=remote(\"import pathlib,json;r=pathlib.Path(%r);p=r/'pre-case.json';print(json.dumps({'pre':json.loads(p.read_text()) if p.exists() else None,'failed':(r/'failure.json').exists()}))\"%SERVER)\n            assert not status['failed'] and time.time()<deadline\n            if status['pre'] and status['pre']['job']==job['name']:break\n            time.sleep(10)\n        a=send(settings,job,deadline);done.append(a)")
    write(dest/'send.py',sender)
    controller=(dest/'controller.py').read_text('utf8')
    controller=replace(controller,'replay.END_MONO = start + SPAN', 'replay.END_MONO = min(start + SPAN, time.monotonic()+1794195779.697194-time.time())')
    controller=replace(controller,"    assert all(s['available'] >= 50 * GIB for s in samples), '50 GiB startup floor not met'", "    if not all(s['available'] >= 50 * GIB for s in samples):\n        raise RuntimeError('50 GiB startup floor not met; continuation stopped without extra case')")
    write(dest/'controller.py',controller)
    collect=(dest/'collect.py').read_text('utf8')
    start=collect.index("    cycles=audit['metrics']['cycles'];bcycles=baseline['cycles']")
    end=collect.index("    # Read the task's resource log",start)
    oldblock=collect[start:end]
    replacement="    if job['case']=='baseline':\n        paired=dict(baseline=job['baseline'],case='baseline',cycles=audit['metrics']['cycles'],layout_sha256=LAYOUT,output_sha256=sha(d/'output.json'))\n        save(d/'paired-result.json',paired)\n    else:\n"+''.join('    '+line+'\n' for line in oldblock.splitlines())
    collect=collect[:start]+replacement+collect[end:];write(dest/'collect.py',collect)
    # Carry prior retained compressed walker byte counts using metadata only.
    budget=read(dest/'budget.json')
    archives=list((old/'accepted').glob('*/walk-events.bin.gz'))
    budget['local_old_walker_bytes']+=sum(p.stat().st_size for p in archives)
    budget['carried_oracle_archives']={str(p):p.stat().st_size for p in archives}
    write(dest/'budget.json',budget)
    manifest.update(unit=unit,server=root,jobs=46,cases={'baseline':{},**manifest['cases']},original_oracle_deadline=1794195779.697194,
                    retained_baselines=13,retained_oracles=21,authorization='2026-11-08 all four routes, unaccepted cases only')
    manifest['files']={n:sha(dest/n) for n in manifest['files']}
    write(dest/'manifest.json',manifest)
    print('32B preparation: baseline 1 + Oracle 45; single lane; prior Oracle deadline preserved')

def check():
    for p in OUT.rglob('*.py'):compile(p.read_bytes(),str(p),'exec')
    inv=read(OUT/'inventory.json');jobs=read(OUT/'thirtytwo/jobs.json')
    assert len(jobs)==46 and len({j['name'] for j in jobs})==46
    assert {j['name'] for j in jobs}==set(inv['baseline']['pending']+inv['oracle']['pending'])
    for lane in ('thirtytwo','full'):
        p=OUT/lane;plan=read(p/'manifest.json');base=p if lane=='thirtytwo' else p/'bundle'
        assert all(sha(base/n)==h for n,h in plan['files'].items())
    write(OUT/'preparation-check.json',dict(time=time.time(),syntax=True,pending_counts=[1,45,33,168],duplicate_cases=False,
        old_results_reaudited=False,old_inputs_scanned=False,formal_cases_started=0))
    print('Preparation checks passed; no formal cases started')

if __name__=='__main__':
    if sys.argv[1:]==['inventory']:
        OUT.mkdir(exist_ok=False);inventory()
    elif sys.argv[1:]==['preflight']:preflight()
    elif sys.argv[1:]==['prepare']:
        b,p,k,t=inventory();pt5();full(k,t);thirtytwo(b,p);check()
    elif sys.argv[1:]==['check']:check()
    else:raise SystemExit('inventory | preflight | prepare | check')
