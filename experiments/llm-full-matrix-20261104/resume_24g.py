"""Recover the fixed 54-case matrix using the archived binary and a single parent per child."""
import datetime
import hashlib
import json
import math
import subprocess
import sys
import tarfile
import time
import traceback
from pathlib import Path
import client
from common import digest, read, save, sha, verify

ORIGINAL = client.REPORT
REPORT = ORIGINAL / 'resume-20261105'
UNIT = 'pim-llm-full-matrix-20261105-r1'
ROOT = '/dev/shm/' + UNIT
LOG_NAME = '2026-11-05-llm-full-model-24g.md'
BRANCH = 'codex/pim-vecmat-20261028'
EXCEPTIONS = {'qwen7b-pwc', 'smollm17-pwc', 'smollm17-l16'}
KEPT = {'smollm17-pte_l1d', 'smollm17-pte_l2', 'smollm17-pte_llc'}
BINARY = '2121e6a0ce48fa564413572dcdcec920ee484288bc76b591dc060acd8a95202a'


def configure_client():
    client.REPORT = REPORT
    client.UNIT = UNIT
    client.ROOT = ROOT


def member(archive, name):
    entry = archive.getmember('./' + name)
    assert entry.isfile() and entry.size < 16_000_000, name
    return archive.extractfile(entry).read()


def prepare():
    audit = read(ORIGINAL/'FINAL_AUDIT.json')
    original = read(ORIGINAL/'manifest.json')
    archive_path = ORIGINAL/'remote-final.tar.gz'
    assert sha(archive_path) == audit['archive_sha256']
    assert audit['accepted'] == 3 and audit['no_matching_children'] and not audit['resource_violations']
    bundle = REPORT/'bundle'
    bundle.mkdir(parents=True, exist_ok=False)
    for name in ('CHECKPOINT.json','REPORT.md','FINAL_AUDIT.json'):
        backup = REPORT/'prior-final'/name
        backup.parent.mkdir(exist_ok=True); backup.write_bytes((ORIGINAL/name).read_bytes())
    files = {}
    summary = {}
    with tarfile.open(archive_path) as archive:
        names = {name.removeprefix('./') for name in archive.getnames()}
        launched = {tag for m,mode in original['cases'] if (tag:=m+'-'+mode) and f'cases/{tag}/launch.json' in names}
        accepted = {tag for tag in launched if f'cases/{tag}/accepted.json' in names}
        assert accepted == KEPT and launched-accepted == EXCEPTIONS
        for tag in sorted(KEPT):
            receipt = json.loads(member(archive,'cases/'+tag+'/accepted.json'))
            assert receipt['exit_statuses']=={'producer':0,'sim':0} and receipt['binary']==BINARY
            folder = ORIGINAL/'raw/cases'/tag
            for name,expected in receipt['evidence'].items():
                assert sha(folder/name)==hashlib.sha256(member(archive,'cases/'+tag+'/'+name)).hexdigest()==expected
            model,mode=tag.split('-',1);definition=next(r for r in original['modes'] if r['name']==mode)
            result=verify(folder,model,definition,original['models'][model],read(ORIGINAL/'bundle'/(model+'-reference.json')))
            assert result=={key:receipt[key] for key in result}
            independent=read(ORIGINAL/'accepted'/(tag+'.json'))
            assert result=={key:independent[key] for key in result}
            files[tag+'-carried.json']=(ORIGINAL/'accepted'/(tag+'.json')).read_bytes()
            summary[tag]=dict(cycles=result['metrics']['cycles'],sha_count=len(receipt['evidence']),exits=receipt['exit_statuses'])

        # This output can be checked scientifically. Its original exit statuses were not captured.
        tag='smollm17-pwc';folder=REPORT/'prior-pwc';folder.mkdir()
        for name in sorted(names):
            if name.startswith('cases/'+tag+'/'):
                basename=Path(name).name
                (folder/basename).write_bytes(member(archive,name))
        previous=verify(folder,'smollm17',next(r for r in original['modes'] if r['name']=='pwc'),
                        original['models']['smollm17'],read(ORIGINAL/'bundle/smollm17-reference.json'))
        assert json.loads((folder/'sim.log').read_bytes().splitlines()[-1])==read(folder/'output.json')['summary']
        assert len({previous['physical_order'],*(read(ORIGINAL/'accepted'/(t+'.json'))['physical_order'] for t in KEPT)})==1
        old_pwc=dict(measurement_sha256=previous['measurement_sha256'],physical_order=previous['physical_order'],
                     cycles=previous['metrics']['cycles'],exit_receipt='missing',files={p.name:sha(p) for p in folder.iterdir()})
        save(REPORT/'prior-pwc-audit.json',old_pwc)

        for model in original['models']:
            for suffix in ('-reference.json','-settings.json','-job.json'):
                name=model+suffix; files[name]=member(archive,name)
        for name in ('validate_case.py','stream_native.py'):
            files[name]=member(archive,name)
        for name,data in files.items():
            if name in original['files']:assert hashlib.sha256(data).hexdigest()==original['files'][name],name
        files['experiment']=member(archive,'experiment')
        assert hashlib.sha256(files['experiment']).hexdigest()==BINARY
        files['build.json']=member(archive,'build.json')
        assert json.loads(files['build.json'])['experiment']==BINARY
    for name in ('common.py','run.py'):
        files[name]=(client.HERE/name).read_bytes()
    gate=read(ORIGINAL/'gates-audit.json')
    assert gate['passed'] and gate['cases']==29 and gate['small_file_sha_checks']==277
    files['gates-audit.json']=(ORIGINAL/'gates-audit.json').read_bytes()
    first_started=read(ORIGINAL/'handover.json')['campaign_started_utc']
    policy=dict(memory_limit_bytes=24*(1<<30),service_memory_max_bytes=24000*(1<<20),
                admission_limit_bytes=23936*(1<<20),min_available=32*(1<<30),ram_limit=512*(1<<20),
                swap=0,wall_seconds=72*3600,explicit_user_approval=True,
                approval='允许24 GiB，优先缩短总时间',retry_approval='三项各补跑一次，取得完整验收回执')
    files['resource-policy.json']=json.dumps(policy,ensure_ascii=False).encode()
    campaign=original['cases'];cases=[v for v in campaign if '-'.join(v) not in KEPT]
    original['models']['smollm17']['previous_pwc']={'measurement_sha256':old_pwc['measurement_sha256'],'physical_order':old_pwc['physical_order']}
    for spec in original['models'].values():spec['require_exit_receipt']=True
    plan=dict(root=ROOT,unit=UNIT,models=original['models'],modes=original['modes'],campaign_cases=campaign,
              cases=cases,carried_cases=[v for v in campaign if '-'.join(v) in KEPT],lanes=8,
              wall_seconds=72*3600,per_case_seconds=12*3600,deadline_utc=first_started+72*3600,
              files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()},resource_policy=policy,log_name=LOG_NAME,
              recovery=dict(binary=BINARY,first_started_utc=first_started,prior_archive_sha256=audit['archive_sha256'],
                            previously_unstarted=48,one_attempt_exceptions=sorted(EXCEPTIONS),previously_accepted=summary))
    assert len(campaign)==54 and len(cases)==51 and len({tuple(v) for v in cases})==51
    assert len(set('-'.join(v) for v in cases)-EXCEPTIONS)==48
    assert plan['deadline_utc']>time.time()
    files['manifest.json']=json.dumps(plan,ensure_ascii=False,indent=1).encode()
    for name,data in files.items():(bundle/name).write_bytes(data)
    save(REPORT/'manifest.json',plan);save(REPORT/'resource-policy.json',policy)
    save(REPORT/'recovery-audit.json',dict(archive_sha256=audit['archive_sha256'],prior_resources=audit['resources'],
        prior_resource_violations=audit['resource_violations'],retained=summary,prior_pwc=old_pwc,
        previously_unstarted=48,authorized_once=sorted(EXCEPTIONS),binary=BINARY,unpacked_bytes=sum(map(len,files.values())),
        gates_reused=29,formal_cases_to_launch=51,deadline_utc=plan['deadline_utc']))
    print('Verified three retained results, one prior output and 51 unique admissions; same frozen binary.',flush=True)


def publish_view(plan):
    checkpoint=read(REPORT/'CHECKPOINT.json')
    fresh=len(list((REPORT/'accepted').glob('*.json')))
    state=read(REPORT/'raw/state.json') if (REPORT/'raw/state.json').exists() else {}
    overall=dict(utc=time.time(),accepted=3+fresh,total=54,retained=3,newly_accepted=fresh,
                 active=list(state.get('active',{})),failed=[r.get('case') for r in state.get('failed',[])],
                 memory_limit_bytes=24*(1<<30),complete=bool(checkpoint.get('complete')) and fresh==51,
                 status=checkpoint['status'],checkpoint='resume-20261105/CHECKPOINT.json')
    save(ORIGINAL/'CHECKPOINT.json',overall)
    body=(f'# 1.7B/7B 完整模型补测\n\n已独立验收 {overall["accepted"]}/54 项。原批次保留 3 项，本次新增 {fresh} 项。'
          f'当前运行 {len(overall["active"])} 项，宿主总内存上限 24 GiB。\n\n'
          '[逐项周期、收益与进展](resume-20261105/REPORT.md) · [当前检查点](CHECKPOINT.json) · '
          '[11月4日停止现场](resume-20261105/prior-final/CHECKPOINT.json)\n')
    temp=ORIGINAL/'REPORT.md.writing';temp.write_text(body,encoding='utf8');temp.replace(ORIGINAL/'REPORT.md')
    return overall


def status():
    configure_client()
    from live_status import status as remote_status
    live=remote_status()
    code="""from pathlib import Path
import json
cg=Path(CG)
row=dict(available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024)
if cg.is_dir():
 for name in ('memory.max','memory.current','memory.swap.max','memory.swap.current'):row[name]=(cg/name).read_text().strip()
print(json.dumps(row))"""
    if live['service']['ControlGroup']:
        import shlex
        remote_cg='/sys/fs/cgroup'+live['service']['ControlGroup']
        live['live_memory']=json.loads(client.remote('python3 -B -c '+shlex.quote(code.replace('CG',repr(remote_cg))),capture_output=True,timeout=30).stdout)
    return live


def run():
    import msvcrt
    configure_client();plan=read(REPORT/'manifest.json')
    with (ORIGINAL/'owner.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        client.preflight()
        seconds=math.floor(plan['deadline_utc']-time.time());assert 0<seconds<=72*3600
        hold=subprocess.Popen(client.SSH+[f"printf 'READY\\n'; timeout {seconds+3600} cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        try:
            assert hold.stdout.readline().strip()==b'READY'
            client.upload()
            command=(f'systemd-run --user --quiet --wait --pipe --collect --unit={UNIT} -p WorkingDirectory={ROOT} '
                     f'-p MemoryMax=24000M -p MemorySwapMax=0 -p LimitAS=12884901888 -p LimitCORE=0 -p Nice=15 '
                     f'-p RuntimeMaxSec={seconds} -p AllowedCPUs=8-23 -p KillMode=control-group '
                     f'taskset -c 8-23 python3 -Bu {ROOT}/run.py')
            with (REPORT/'service.log').open('xb') as log:
                proc=subprocess.Popen(client.SSH+[command],stdin=subprocess.DEVNULL,stdout=log,stderr=log)
                while True:
                    try:
                        names=client.collect(plan);publish_view(plan)
                        if proc.poll() is not None:
                            live=status()
                            if live['service']['ActiveState']!='active' and not live['running']:break
                    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as error:print('Collection retry:',repr(error),flush=True)
                    time.sleep(20)
            names=client.collect(plan)
            client.finish(plan,names,proc.returncode)
            final=publish_view(plan);save(REPORT/'CAMPAIGN_FINAL.json',final)
            publish_completion(plan)
        except Exception:
            save(REPORT/f'client-failure-{int(time.time())}.json',dict(utc=time.time(),error=traceback.format_exc()))
            raise
        finally:hold.stdin.close();hold.wait(timeout=30)


def publish_completion(plan):
    paths=[REPORT/name for name in ('FINAL_AUDIT.json','CAMPAIGN_FINAL.json','CHECKPOINT.json','REPORT.md','final-identity.json')]
    paths += [ORIGINAL/'CHECKPOINT.json',ORIGINAL/'REPORT.md',client.REPO/'docs/change-log'/plan['log_name']]
    args=[str(path.relative_to(client.REPO)) for path in paths];receipt={'utc':time.time()}
    def git(*options,timeout=45):
        return subprocess.run(['git',*options],cwd=client.REPO,text=True,capture_output=True,check=True,timeout=timeout).stdout.strip()
    try:
        assert git('branch','--show-current')==BRANCH and not git('diff','--cached','--name-only')
        git('add','--',*args)
        assert set(git('diff','--cached','--name-only').replace('\\','/').splitlines()) <= {a.replace('\\','/') for a in args}
        git('diff','--cached','--check');git('commit','--only','-m','Record completed full-model 24 GiB campaign audit','--',*args)
        head=git('rev-parse','HEAD');receipt['local_commit']=head
        opts=('-c','http.version=HTTP/1.1','-c','http.sslBackend=openssl')
        target='refs/heads/'+BRANCH;prior=git(*opts,'ls-remote','--heads','origin',target).split()[0]
        git('merge-base','--is-ancestor',prior,head)
        git(*opts,'push','origin',head+':'+target,timeout=90)
        receipt['remote_verified']=git(*opts,'ls-remote','--heads','origin',target).split()[0]==head
    except Exception as error:
        receipt.update(remote_verified=False,error=str(error),detail=getattr(error,'stderr',None))
    save(REPORT/'final-publication.json',receipt)


if __name__=='__main__':
    if sys.argv[1:]==['prepare']:prepare()
    elif sys.argv[1:]==['run']:run()
    elif sys.argv[1:]==['status']:
        row=status();save(REPORT/'verified-live.json',row)
        print(json.dumps({'service':row['service'],'simulators':[(r['case'],r['affinity'],r['cpu_ticks']) for r in row['running'] if r['role']=='sim'],
                          'memory':row.get('live_memory'),'failures':row['failures']},ensure_ascii=False))
    else:raise SystemExit('prepare | run | status')
