"""One local owner for deployment, bounded parallel replay, and independent archival."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import time
import traceback
import zipfile

HERE=Path(__file__).resolve().parent;REPO=HERE.parents[1]
REPORT=REPO/'reports/llm-walker-only'
STAGE=REPO/'reports/stage541-layer-sampling'
ROOT='/dev/shm/pim-llm-walker-only-20261104-v1'
UNIT='pim-llm-walker-only-20261104-v1'
SSH=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','IdentitiesOnly=yes',
     '-o','ConnectTimeout=10','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=4','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server']
sys.path.append(str(HERE.parent/'stage541-layer-sampling'))
from audit import read,save,sha,verify
def remote(command,**kw):
    if 'input' not in kw and 'stdin' not in kw:kw['stdin']=subprocess.DEVNULL
    return subprocess.run(SSH+[command],check=True,**kw)
def service(entry,unit,seconds):
    return (f'systemd-run --user --quiet --wait --pipe --collect --unit={unit} -p WorkingDirectory={ROOT} '
            f'-p MemoryMax=7400M -p MemorySwapMax=0 -p LimitAS=12884901888 -p LimitCORE=0 -p Nice=15 '
            f'-p RuntimeMaxSec={seconds} -p AllowedCPUs=8-11 -p KillMode=control-group '
            f'taskset -c 8-11 python3 -Bu {ROOT}/{entry}')
def prepare():
    REPORT.mkdir(exist_ok=True)
    files={p.name:p.read_bytes() for p in [HERE/'observer.h',HERE/'observer_test.cc',HERE/'instrument.py',HERE/'run.py',HERE/'audit.py',
           HERE.parent/'qwen-layer5-prefetch/build.py',HERE.parent/'qwen-layer5-prefetch/walk_delta.h',
           HERE.parent/'stage541-layer-sampling/validate_case.py',STAGE/'evidence/runner.cc']}
    mmu=(REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text()
    specs={}
    for model in ('smollm17','qwen7b'):
        old=STAGE/'evidence/runs'/f'{model}-layer-005-w1-baseline'
        job=read(old/'job.json');s=read(old/'output.json')['summary']
        receipt=read(STAGE/'traces'/(model+'-layer-005.receipt.json'))
        name=model+'-layer-005.jsonl.gz'
        assert receipt['verified_locally'] and (STAGE/'traces'/name).stat().st_size==receipt['bytes']<384*(1<<20)
        specs[model]=dict(file=name,bytes=receipt['bytes'],sha256=receipt['sha256'],job=job,
                          pages=s['physical_layout']['data_pages'],layout=s['physical_layout']['layout_sha256'])
        ref=dict(config=read(old/'config.json'),mmu=mmu,measurement=s['measurement'],whole_cycles=s['cycles'],metrics=read(old/'metrics.json'))
        files[model+'-reference.json']=json.dumps(ref).encode()
        markers=[json.loads(x) for x in (REPO/'reports/stage540-sampled-traces/inputs'/(model+'-markers.jsonl')).read_text().splitlines()]
        ends={x['invocation_id']:x['seq'] for x in markers if x['event']=='PIM_GEMV_END'}
        rows=[]
        for x in markers:
            if x['event']!='PIM_GEMV_BEGIN':continue
            b,e=x['seq'],ends[x['invocation_id']]
            if e<=job['warmup_begin'] or b>=job['end']:continue
            rows.append([b-job['warmup_begin']+1,e-job['warmup_begin']+1,x['matrix_va'],x['ldm_elements'],x['m'],x['k'],x['invocation_id']])
        assert len(rows)==14,(model,len(rows))
        files[model+'-bands.txt']=''.join(' '.join(map(str,r))+'\n' for r in rows).encode()
    plan=dict(models=specs,files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()},root=ROOT,unit=UNIT,
              modes=['walker16'],cpus=list(range(8,12)),formal_cases=2,
              baseline='reports/llm-translation-queues/raw/{model}-base',only_change={'walkers':[4,16]})
    files['manifest.json']=json.dumps(plan).encode();save(REPORT/'manifest.json',plan)
    for model in specs:
        (REPORT/(model+'-bands.txt')).write_bytes(files[model+'-bands.txt'])
        (REPORT/(model+'-reference.json')).write_bytes(files[model+'-reference.json'])
    return files,plan
def upload(files):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
        for n,data in files.items():z.writestr(n,data)
    data=b.getvalue()
    cmd="import hashlib,io,sys,zipfile,pathlib; b=sys.stdin.buffer.read(16000000); assert hashlib.sha256(b).hexdigest()=='%s'; z=zipfile.ZipFile(io.BytesIO(b)); assert all(pathlib.Path(n).name==n and not pathlib.Path(n).exists() for n in z.namelist()); z.extractall()"%hashlib.sha256(data).hexdigest()
    remote(f'cd {ROOT} && python3 -B -c "{cmd}"',input=data,timeout=90)
def collect(plan):
    names=remote(f"cd {ROOT} && find . -maxdepth 2 -type f \\( -name accepted.json -o -name failure.json -o -name guard-failure.json -o -name case-failures.json -o -name launch.json -o -name gate-passed.json -o -name complete.json \\) -printf '%P\\n'",capture_output=True,timeout=30).stdout.decode().splitlines()
    for name in sorted(names):
        assert all(x not in ('','.','..') for x in name.split('/'))
        target=REPORT/'raw'/name
        if target.exists() and not name.endswith('failures.json'):continue
        if name.endswith('/accepted.json'):
            case=name.split('/')[0];target.parent.mkdir(parents=True,exist_ok=True)
            receipt=json.loads(remote(f'cat {ROOT}/{name}',capture_output=True,timeout=30).stdout)
            members=sorted([*receipt['evidence'],'accepted.json'])
            assert all(Path(n).name==n for n in members)
            pack=target.parent/'evidence.tgz'
            with pack.with_suffix('.part').open('wb') as out:
                remote(f'cd {ROOT}/{case} && tar czf - '+' '.join(members),stdout=out,timeout=900)
            pack.with_suffix('.part').replace(pack)
            with tarfile.open(pack) as tar:
                assert sorted(tar.getnames())==members
                for n in members:
                    assert tar.getmember(n).isfile()
                    if n=='accepted.json':continue
                    with tar.extractfile(n) as src,(target.parent/n).open('wb') as dest:
                        import shutil;shutil.copyfileobj(src,dest)
            for n,d in receipt['evidence'].items():assert sha(target.parent/n)==d
            if not case.startswith('gate-'):
                model,mode=case.split('-',1)
                independent=verify(target.parent,model,mode,plan['models'][model],read(REPORT/(model+'-reference.json')))
                # JSON object keys are strings on both sides of the transport.
                # Normalize only serialization types, retaining every value.
                normalized=json.loads(json.dumps(independent))
                assert normalized=={k:receipt[k] for k in normalized}
                independent.update(seconds=receipt['seconds'],binary=receipt['binary'],archive_sha256=sha(pack),evidence=receipt['evidence'])
                save(REPORT/'accepted'/(case+'.json'),independent)
            save(target,receipt)
            print('INDEPENDENTLY ACCEPTED',case,receipt.get('metrics',{}).get('cycles'),flush=True)
        else:save(target,json.loads(remote(f'cat {ROOT}/{name}',capture_output=True,timeout=30).stdout))
    save(REPORT/'CHECKPOINT.json',dict(utc=time.time(),accepted=len(list((REPORT/'accepted').glob('*.json'))),remote_files=names,complete='complete.json' in names))
    return names
def main():
    files,plan=prepare()
    hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 45000 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        assert hold.stdout.readline().strip()==b'READY'
        remote(f'umask 077; mkdir {ROOT}',timeout=30)
        upload(files)
        with (REPORT/'build.log').open('xb') as log:remote(service('instrument.py',UNIT+'-build',600),stdout=log,stderr=log,timeout=650)
        save(REPORT/'build.json',json.loads(remote(f'cat {ROOT}/build.json',capture_output=True).stdout))
        save(REPORT/'observer-tests.json',json.loads(remote(f'cat {ROOT}/observer-tests.json',capture_output=True).stdout))
        for model,spec in plan['models'].items():
            n=spec['file'];cmd=(f'cd {ROOT} && umask 077 && test ! -e {n} && test ! -e {n}.part && '
                f'cat > {n}.part && echo "{spec["sha256"]}  {n}.part" | sha256sum -c - && mv -T {n}.part {n}')
            with (STAGE/'traces'/n).open('rb') as src:remote(cmd,stdin=src,timeout=900)
        with (REPORT/'remote.log').open('xb') as log:
            p=subprocess.Popen(SSH+[service('run.py',UNIT,12*3600)],stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            while p.poll() is None:
                try:collect(plan)
                except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:print('Read/collect retry',repr(exc),flush=True)
                time.sleep(20)
            names=collect(plan)
        with (REPORT/'raw/resources.jsonl').open('wb') as out:remote(f'cat {ROOT}/resources.jsonl',stdout=out,timeout=30)
        if p.returncode or 'complete.json' not in names:
            diagnostic=remote(f"cd {ROOT} && find . -maxdepth 2 -name sim.log -exec tail -c 1500 {{}} \\;",capture_output=True,timeout=30)
            (REPORT/'failure-tails.log').write_bytes(diagnostic.stdout)
            raise RuntimeError('experiment stopped; evidence kept; no automatic replay')
        assert len(list((REPORT/'accepted').glob('*.json')))==2
        save(REPORT/'COMPLETE.json',dict(accepted=2,utc=time.time(),remote_complete=read(REPORT/'raw/complete.json')))
        save(REPORT/'remote-files.json',remote(f"cd {ROOT} && find . -type f -printf '%P\\n'",capture_output=True,timeout=30).stdout.decode().splitlines())
        import finalize
        finalize.main()
        import closeout
        closeout.main()
        finalize.mark_closed()
    except Exception:
        save(REPORT/f'client-failure-{int(time.time())}.json',dict(error=traceback.format_exc()))
        raise
    finally:hold.stdin.close();hold.wait(timeout=30)
if __name__=='__main__':main()
