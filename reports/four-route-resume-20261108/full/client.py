"""Exclusive Windows owner: deploy small files, collect and independently validate."""
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import traceback
import zipfile
from common import BASE, MODELS, REMOTE_ROOT as ROOT, ROOT_NAME as UNIT, configs, digest, modes, read, save, sha, verify

HERE=Path(__file__).resolve().parent;REPO=HERE.parents[1]
REPORT=REPO/'reports/llm-full-matrix-20261104'
STAGE=REPO/'reports/stage541-layer-sampling'
SSH=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','IdentitiesOnly=yes',
     '-o','ConnectTimeout=10','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=4','-i',
     'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server']


def remote(command,**kw):
    if 'input' not in kw and 'stdin' not in kw:kw['stdin']=subprocess.DEVNULL
    return subprocess.run(SSH+[command],check=True,**kw)


def service(entry,unit,seconds):
    return (f'systemd-run --user --quiet --wait --pipe --collect --unit={unit} -p WorkingDirectory={ROOT} '
            f'-p MemoryMax=7400M -p MemorySwapMax=0 -p LimitAS=12884901888 -p LimitCORE=0 -p Nice=15 '
            f'-p RuntimeMaxSec={seconds} -p AllowedCPUs=8-23 -p KillMode=control-group '
            f'taskset -c 8-23 python3 -Bu {ROOT}/{entry}')


def prepare(expanded=False):
    target=REPORT/'bundle';target.mkdir(parents=True,exist_ok=False)
    sources=[HERE/'common.py',HERE/'run.py',HERE/'instrument.py',HERE/'full_observer.h',
             HERE.parent/'llm-translation-queues/observer.h',HERE.parent/'qwen-layer5-prefetch/walk_delta.h',
             HERE.parent/'qwen-layer5-classics/classic.h',HERE.parent/'stage541-layer-sampling/validate_case.py',
             STAGE/'evidence/runner.cc']
    files={p.name:p.read_bytes() for p in sources}
    build=(HERE.parent/'qwen-layer5-prefetch/build.py').read_text()
    for old,new in [
        ("mmu=compile_unit('mmu.cc',mmu_observer or patch_mmu,", "mmu=compile_unit('mmu.cc',lambda src: mmu_observer(patch_mmu(src)) if mmu_observer else patch_mmu(src),"),
        ('    if mmu_observer is None:', '    if True:')]:
        assert build.count(old)==1;build=build.replace(old,new)
    files['build.py']=build.encode()
    stream=(HERE.parent/'stage541-layer-sampling/stream_native.py').read_text()
    for old,new in [('os.sched_setaffinity(0,{2})',"os.sched_setaffinity(0,{int(os.environ['FULL_PROD_CPU'])})"),
                    ("Path(job['producer_result'])","Path(os.environ['FULL_PRODUCER_RESULT'])")]:
        assert stream.count(old)==1;stream=stream.replace(old,new)
    files['stream_native.py']=stream.encode()
    specs={};mmu=(REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text()
    for model in MODELS:
        old=STAGE/'evidence/runs'/f'{model}-full-baseline'
        settings=read(STAGE/(model+'-settings.json'));job=read(old/'job.json');producer=read(old/'producer.json')
        output=read(old/'output.json');metrics=read(old/'metrics.json');cfg=read(old/'config.json')
        assert producer['source_identity']==settings['source_identity']
        specs[model]=dict(pages=settings['page_count'],layout=metrics['layout_sha256'],job=job,
                          normalized_sha256=producer['normalized_plain_sha256'],input_counts=producer['counts'],
                          source_identity=settings['source_identity'],source=settings['source'],
                          baseline_output_sha256=sha(old/'output.json'),baseline_cycles=metrics['cycles'])
        reference=dict(config=cfg,mmu=mmu,metrics=metrics,measurement_sha256=digest(output['summary']['measurement']))
        files[model+'-reference.json']=json.dumps(reference).encode()
        files[model+'-settings.json']=(STAGE/(model+'-settings.json')).read_bytes()
        files[model+'-job.json']=(old/'job.json').read_bytes()
    # Read only the small prefix needed for gates; do not scan/hash the old archive.
    limit=16384;warm=32;pim=0;gate=io.BytesIO()
    with gzip.open(STAGE/'traces/smollm17-layer-005.jsonl.gz','rb') as src:
        header=json.loads(next(src));header.update(host_instruction_limit=limit,measurement_begin_event_seq=warm,scope='observer equivalence gate')
        gate.write(json.dumps(header).encode()+b'\n');gate.write(next(src))
        for i in range(limit+1):
            line=next(src);gate.write(line);pim+=warm<=i<limit and b'"event":"PIM_OP"' in line
    assert pim==1238
    files['gate.jsonl']=gate.getvalue()
    files['gate-original-output.json']=(REPO/'reports/llm-translation-queues/raw/gate-base-experiment/output.json').read_bytes()
    historic=[]
    for name in ('l16','s16','w16','mem16','io4','pte4'):
        p=REPO/'reports/llm-translation-queues/raw'/('gate-'+name+'-experiment')/'output.json'
        assert p.exists();files['golden-'+name+'.json']=p.read_bytes();historic.append(name)
    selected=modes(expanded)
    # Long 7B cases and all Oracle/parallelism controls are placed first.
    cases=[(model,m['name']) for m in selected for model in ('qwen7b','smollm17')]
    plan=dict(root=ROOT,unit=UNIT,models=specs,modes=selected,cases=cases,expanded=expanded,
              gate=dict(job=dict(unit='gate',begin=warm,end=limit,warmup_begin=0,expected_pim=pim)),
              historic_gates=historic,files={n:hashlib.sha256(b).hexdigest() for n,b in files.items()},
              lanes=8,wall_seconds=20*3600,per_case_seconds=12*3600,
              old_baselines_reused=True,source_files={str(p.relative_to(REPO)):sha(p) for p in sources})
    files['manifest.json']=json.dumps(plan,ensure_ascii=False,indent=1).encode()
    for name,data in files.items():(target/name).write_bytes(data)
    save(REPORT/'manifest.json',plan)
    save(REPORT/'CHECKPOINT.json',dict(status='prepared',accepted=0,total=len(cases),running=False,utc=time.time()))
    print('Prepared',len(cases),'formal cases;',len(selected)+2,'short gates; bytes',sum(map(len,files.values())))


def preflight():
    plan=read(REPORT/'manifest.json')
    specs={k:dict(source=v['source'],identity=v['source_identity']) for k,v in plan['models'].items()}
    code='''import json,os,pathlib,time
specs=SPEC
out={'utc':time.time(),'sources':{},'processes':[],'affinity':sorted(os.sched_getaffinity(0))}
for name,v in specs.items():
 p=pathlib.Path(v['source']);s=p.stat();identity=dict(bytes=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)
 assert identity==v['identity'],name
 out['sources'][name]=identity
for p in pathlib.Path('/proc').iterdir():
 if not p.name.isdigit() or int(p.name) in (os.getpid(),os.getppid()):continue
 try:
  raw=(p/'cmdline').read_bytes();args=raw.split(b'\\0');cmd=raw.replace(b'\\0',b' ').decode(errors='replace')
  exe=os.readlink(p/'exe')
  if not ('/dev/shm/pim-' in cmd or '/memfd:' in exe or 'pim_ooo' in exe):continue
  if b'-c' in args:continue
  row=dict(pid=int(p.name),command=cmd,exe=exe,start_ticks=int((p/'stat').read_text().rsplit(')',1)[1].split()[19]),pgid=os.getpgid(int(p.name)),sid=os.getsid(int(p.name)),affinity=sorted(os.sched_getaffinity(int(p.name))))
  out['processes'].append(row)
 except (FileNotFoundError,ProcessLookupError,PermissionError):pass
out['available']=int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
assert out['available']>=40*(1<<30)
assert not any(set(r['affinity']) & set(range(8,24)) for r in out['processes']),out['processes']
assert not pathlib.Path(ROOT).exists(),'task root already exists; inspect, do not restart'
print(json.dumps(out))
'''.replace('SPEC',repr(specs)).replace('ROOT',repr(ROOT))
    row=json.loads(remote('python3 -B -c '+shlex.quote(code),capture_output=True,timeout=30).stdout)
    save(REPORT/'preflight.json',row);print(json.dumps(row,ensure_ascii=False),flush=True)


def upload():
    raw=io.BytesIO()
    with zipfile.ZipFile(raw,'w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted((REPORT/'bundle').iterdir()):z.writestr(path.name,path.read_bytes())
    payload=raw.getvalue();assert len(payload)<16_000_000
    code=("import hashlib,io,sys,zipfile,pathlib; data=sys.stdin.buffer.read(16000000); "
          f"assert hashlib.sha256(data).hexdigest()=='{hashlib.sha256(payload).hexdigest()}'; "
          "z=zipfile.ZipFile(io.BytesIO(data)); assert all(pathlib.Path(n).name==n and not pathlib.Path(n).exists() for n in z.namelist()); z.extractall()")
    remote(f'umask 077; mkdir {ROOT} && cd {ROOT} && python3 -B -c '+shlex.quote(code),input=payload,timeout=90)


def collect(plan):
    code=f'''import json,pathlib
r=pathlib.Path({ROOT!r})
names=[str(p.relative_to(r)) for p in (r/'cases').glob('*/*') if p.name in ('accepted.json','failure.json','launch.json')]
names += [p.name for p in r.iterdir() if p.is_file() and p.name in ('state.json','complete.json','failure.json','guard-failure.json','gate-passed.json','controller-launch.json')]
print(json.dumps(names))
'''
    names=json.loads(remote('python3 -B -c '+shlex.quote(code),capture_output=True,timeout=30).stdout)
    for name in sorted(names):
        parts=name.split('/');assert all(x not in ('','.','..') for x in parts)
        dst=REPORT/'raw'/name
        if dst.exists() and name!='state.json':continue
        if name.endswith('/accepted.json'):
            tag=parts[1];dst.parent.mkdir(parents=True,exist_ok=True)
            receipt=json.loads(remote(f'cat {ROOT}/{name}',capture_output=True,timeout=30).stdout)
            members=sorted([*receipt['evidence'],'accepted.json'])
            assert all(Path(n).name==n for n in members)
            pack=dst.parent/'evidence.tgz'
            with pack.with_suffix('.part').open('wb') as out:
                remote(f'cd {ROOT}/cases/{tag} && tar czf - '+' '.join(members),stdout=out,timeout=900)
            pack.with_suffix('.part').replace(pack)
            with tarfile.open(pack) as tar:
                assert sorted(tar.getnames())==members
                for member in members:
                    assert tar.getmember(member).isfile()
                    if member=='accepted.json':continue
                    with tar.extractfile(member) as src,(dst.parent/member).open('wb') as out:shutil.copyfileobj(src,out)
            for member,h in receipt['evidence'].items():assert sha(dst.parent/member)==h,(tag,member)
            if not receipt['gate']:
                model,mode=tag.split('-',1);row=next(m for m in plan['modes'] if m['name']==mode)
                independent=verify(dst.parent,model,row,plan['models'][model],read(REPORT/'bundle'/(model+'-reference.json')))
                assert independent=={k:receipt[k] for k in independent}
                independent.update(seconds=receipt['seconds'],binary=receipt['binary'],evidence=receipt['evidence'],utc=time.time())
                save(REPORT/'accepted'/(tag+'.json'),independent)
            save(dst,receipt);print('INDEPENDENT SHA/COUNTS',tag,flush=True)
        else:save(dst,json.loads(remote(f'cat {ROOT}/{name}',capture_output=True,timeout=30).stdout))
    accepted=len(list((REPORT/'accepted').glob('*.json')))
    state=read(REPORT/'raw/state.json') if (REPORT/'raw/state.json').exists() else {}
    save(REPORT/'CHECKPOINT.json',dict(utc=time.time(),status='running' if 'complete.json' not in names else 'awaiting_final_audit',
        accepted=accepted,total=len(plan['cases']),complete=False,active=list(state.get('active',{})),
        controller=state.get('controller'),failure='failure.json' in names or 'guard-failure.json' in names))
    results(plan,final=False)
    return names


def results(plan,final=False):
    accepted={p.stem:read(p) for p in (REPORT/'accepted').glob('*.json')}
    display_cases=plan.get('campaign_cases',plan['cases'])
    for model,mode in plan.get('carried_cases',[]):
        tag=model+'-'+mode
        assert tag not in accepted
        accepted[tag]=read(REPORT/'bundle'/(tag+'-carried.json'))
    lines=['# 1.7B/7B 完整模型补测','',f'独立验收 {len(accepted)}/{len(display_cases)} 项。'+('批次已结束。' if final else '本页由本轮唯一后台助手更新。'),
           '', '既有真实 CPU+PIM trace，全层1个decode token预热、1个decode token测量。原Stage541布局与full_pages；总周期以各自旧完整baseline为分母。短窗仅作程序等价和配置门禁，不算正式结果。',
           '', '|模型|配置|测量周期|相对原baseline节省|加速比|同MSHR预取净节省|主机分钟|','|---|---|---:|---:|---:|---:|---:|']
    for model,mode in display_cases:
        r=accepted.get(model+'-'+mode)
        if r:
            paired='—'
            if r['group']=='prefetch':
                slots=int(mode.rsplit('_m',1)[1]);control=accepted.get(model+'-'+('l16' if slots==16 else 'mshr1088')) if slots!=4 else None
                base=plan['models'][model]['baseline_cycles'] if slots==4 else control['metrics']['cycles'] if control else None
                paired=f'{100*(1-r["metrics"]["cycles"]/base):+.6f}%' if base else '等待同槽位对照'
            lines.append(f'|{model}|{mode}|{r["metrics"]["cycles"]:,}|{100*r["reduction"]:+.6f}%|{r["speedup"]:.6f}×|{paired}|{r["seconds"]/60:.1f}|')
    lines+=['','L1/STLB Oracle、原pc_role_stride及配对4KiB/2MiB提前放回完整结果已存在，本轮不重跑。大页使用另一套布局，结果另表保留，不能混用baseline。',
            'pte_l1d/l2/llc为真实PTE缓存路径的服务上限Oracle；pte4为增大并行资源后的理想4周期PTE返回，二者语义不同。负值原样保留。',
            '队列逐页分段仅对本批并行度配置启用；历史完整baseline没有该观察器，不能虚构其分段。','',
            '[配置及输入清单](manifest.json) · [计划](PLAN.md) · [状态](CHECKPOINT.json)']
    path=REPORT/'REPORT.md';temp=path.with_suffix('.md.writing')
    temp.write_text('\n'.join(lines)+'\n',encoding='utf8');temp.replace(path)


def finish(plan,names,returncode):
    from live_status import status
    actual=status();save(REPORT/'final-identity.json',actual)
    assert not actual['running'] and actual['service']['ActiveState']!='active','server still running; collection only'
    # Preserve the entire bounded task directory, including failures, before ending the SSH owner.
    with (REPORT/'remote-final.tar.gz').open('xb') as out:
        remote(f'tar czf - -C {ROOT} .',stdout=out,timeout=900)
    final={};rows=0;violations=[]
    with tarfile.open(REPORT/'remote-final.tar.gz') as tar:
        resource=tar.extractfile('./resources.jsonl')
        for line in resource:
            r=json.loads(line);rows+=1
            allowed=read(REPORT/'resource-policy.json')['memory_limit_bytes'] if (REPORT/'resource-policy.json').exists() else 8*(1<<30)
            limit=r.get('limit',8*(1<<30))
            if not (limit<=allowed and r['swap']==0 and r['swapmax']=='0' and r['rss']+r['ram']<limit
                    and r['ram']<512*(1<<20) and r['available']>=32*(1<<30)):violations.append(r)
    for model in plan['models']:
        rs=[read(p) for p in (REPORT/'accepted').glob(model+'-*.json')]
        assert len({r['physical_order'] for r in rs})<=1
    count=len(list((REPORT/'accepted').glob('*.json')))
    final.update(utc=time.time(),accepted=count,total=len(plan['cases']),complete=not violations and 'complete.json' in names and count==len(plan['cases']),
                 returncode=returncode,resources=rows,archive_sha256=sha(REPORT/'remote-final.tar.gz'),
                 resource_violations=violations,server_root_preserved=True,rerun_started_cases=False,
                 no_matching_children=True)
    save(REPORT/'FINAL_AUDIT.json',final);save(REPORT/'CHECKPOINT.json',dict(final,status='complete' if final['complete'] else 'stopped_with_evidence'))
    results(plan,final=True)
    log=REPO/'docs/change-log'/plan.get('log_name','2026-11-04-llm-full-model-overnight.md')
    with log.open('a',encoding='utf8') as out:
        out.write(f'\n后台结束时间UTC epoch {final["utc"]:.0f}：{count}/{len(plan["cases"])}项独立验收；资源样本{rows}，complete={final["complete"]}。最终证据与失败保存在本轮目录。后台只写本轮文件，最终结果尚待普通Git同步和人工结论复核。\n')


def main():
    import msvcrt
    REPORT.mkdir(exist_ok=True)
    with (REPORT/'owner.lock').open('a+b') as lock:
        lock.seek(0);lock.write(b'1');lock.flush();lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        plan=read(REPORT/'manifest.json');preflight();p=None
        hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 75600 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        try:
            assert hold.stdout.readline().strip()==b'READY'
            upload()
            with (REPORT/'build.log').open('xb') as log:remote(service('instrument.py',UNIT+'-build',600),stdout=log,stderr=log,timeout=650)
            save(REPORT/'build.json',json.loads(remote(f'cat {ROOT}/build.json',capture_output=True,timeout=30).stdout))
            with (REPORT/'remote.log').open('xb') as log:
                p=subprocess.Popen(SSH+[service('run.py',UNIT,plan['wall_seconds']+60)],stdin=subprocess.DEVNULL,stdout=log,stderr=log)
                while True:
                    try:collect(plan)
                    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:print('COLLECT RETRY',repr(exc),flush=True)
                    if p.poll() is not None:
                        from live_status import status
                        try:
                            live=status();save(REPORT/'transport-exit-identity.json',live)
                            if live['service']['ActiveState']!='active' and not live['running']:break
                        except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:print('STATUS RETRY',repr(exc),flush=True)
                    time.sleep(30)
                names=collect(plan)
                finish(plan,names,p.returncode)
        except Exception:
            save(REPORT/f'client-failure-{int(time.time())}.json',dict(error=traceback.format_exc(),utc=time.time()))
            if p is not None and p.poll() is None:
                try:
                    remote(f'test -d {ROOT} && printf audit-failed > {ROOT}/stop-request.json',timeout=30)
                    p.wait(timeout=60)
                except Exception:pass
            try:
                with (REPORT/f'failure-preserved-{int(time.time())}.tar.gz').open('xb') as out:
                    remote(f'tar czf - -C {ROOT} .',stdout=out,timeout=900)
            except Exception:pass
            raise
        finally:
            hold.stdin.close();hold.wait(timeout=30)


if __name__=='__main__':
    if sys.argv[1:]==['prepare']:prepare()
    elif sys.argv[1:]==['prepare-expanded']:prepare(True)
    elif sys.argv[1:]==['preflight']:preflight()
    elif sys.argv[1:]==['run']:main()
    else:raise SystemExit('prepare | prepare-expanded | preflight | run')
