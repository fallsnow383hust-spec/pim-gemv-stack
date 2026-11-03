"""Observe the two full layer-five baselines on separate cores, then verify their original measurements."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'llm-seven-tlb-capacity'))
from evidence import HIST, REPO, manifest, read
from launch import SSH, save

REPORT=REPO/'reports/llm-layer5-eviction'
RAW=REPORT/'raw'


def verify(blob,model,plan):
    unit=model+'-layer-005'
    ref=HIST/'evidence/runs'/(unit+'-w1-baseline')
    original=read(ref/'output.json')['summary']
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as tar:
        def raw(name): return tar.extractfile(name).read()
        d=f'runs/{unit}-4-off/'
        complete=json.loads(raw('complete.json'))
        rec=json.loads(raw(d+'receipt.json'))
        assert rec==complete['row'] and complete['unit']==unit and rec['status']=='passed'
        result=raw(d+'output.json')
        assert hashlib.sha256(result).hexdigest()==rec['output_sha256']
        summary=json.loads(result)['summary']
        assert summary['measurement']==original['measurement'] and summary['cycles']==original['cycles']
        assert summary['physical_layout']==original['physical_layout']
        assert json.loads(raw(d+'config.json'))==read(ref/'config.json')
        assert raw(d+'mmu.cfg').decode().splitlines()==(REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text().splitlines()
        audit=raw(d+'audit.log')
        lines=audit.decode().splitlines()
        binaries=json.loads(raw('build.json'))
        assert binaries['stock']==plan['stock'] and rec['measurement_sha256']==plan['cases'][unit]['baseline']
    rows={}
    examples={}
    for line in lines:
        if not line.startswith('EV_'): continue
        label,role,level,*nums=line.split()
        owner={'1':'pim_matrix','2':'pim_vector'}[role]
        tier={'0':'L1','1':'STLB'}[level]
        key=owner+'_'+tier
        if label=='EV_EXAMPLE':
            assert key not in examples
            vpn,e,r=map(int,nums)
            assert r>=e
            examples[key]=dict(vpn=vpn,eviction_cycle=e,next_demand_cycle=r)
        else:
            assert label=='EV_TOTAL' and key not in rows
            req,pages,ev,ret,never,ue,ur=map(int,nums)
            assert req==original['measurement']['translation_accounting']['by_owner'][owner]['requests']
            assert ret+never==ev and ur<=ue<=pages and ur<=ret<=ev
            rows[key]=dict(requests=req,pages=pages,evictions=ev,later_demand=ret,no_later_demand=never,
                           distinct_evicted_pages=ue,distinct_pages_reaccessed=ur)
    assert len(rows)==4 and set(examples)=={k for k,v in rows.items() if v['later_demand']}
    return dict(unit=unit,rows=rows,examples=examples,binaries=binaries,source_sha256=plan['files'],
                audit_log_sha256=hashlib.sha256(audit).hexdigest(),archive_sha256=hashlib.sha256(blob).hexdigest(),
                output_sha256=rec['output_sha256'],measurement_sha256=rec['measurement_sha256'],
                sample_sha256=plan['cases'][unit]['sha256'],cycles=summary['measurement']['cycles'],
                seconds=rec['wall_seconds'],peak_service_memory=rec['peak_service_memory'],min_available=rec['min_available'])


def replay(model, *, report=REPORT, extra=None, prefix='pim-evict', check=verify, version='v1', entry='observe.py'):
    m,files=manifest()
    unit=model+'-layer-005'
    spec=m['cases'][unit]
    cpus=[11,10] if model=='qwen7b' else [15,14]
    limit='5G' if model=='qwen7b' else '2304M'
    files={n:files[n] for n in ('jobs.py','build.py','source-mmu.cfg','runner.cc','walk_delta.h','validate_case.py',model+'-config.json')}
    files.update({p.name:p for p in (extra or [HERE/'eviction.h',HERE/'observe.py'])})
    plan=dict(order=[unit],cases={unit:spec},controls={model:m['controls'][model]},cpus=cpus,stock=m['stock'],
              files={n:hashlib.sha256(p.read_bytes()).hexdigest() for n,p in files.items()})
    dest=report/'raw'/model
    dest.mkdir(parents=True,exist_ok=False)
    save(dest/'manifest.json',plan)
    container=io.BytesIO()
    with tarfile.open(fileobj=container,mode='w:gz') as tar:
        for n,p in {**files,'manifest.json':dest/'manifest.json'}.items(): tar.add(p,arcname=n)
    bundle=container.getvalue()
    name=f'{prefix}-{model}-layer5-20261103-{version}'
    root='/dev/shm/'+name
    assert spec['bytes'] < 384*2**20
    affinity=','.join(map(str,cpus))
    cmd=f"""set -eu
umask 077
test "$(awk '/MemAvailable:/ {{print $2}}' /proc/meminfo)" -ge 34078720
mkdir {root}
cd {root}
head -c {len(bundle)} | tar xzf -
head -c {spec['bytes']} > {spec['file']}
systemd-run --user --unit={name} --quiet --wait --pipe --collect -p MemoryMax={limit} -p MemorySwapMax=0 -p LimitAS=12G -p Nice=15 -p RuntimeMaxSec=1800 -p AllowedCPUs={affinity} taskset -c {affinity} python3 -Bu {root}/{entry} </dev/null 1>&2
tar czf evidence.tgz runs build.json complete.json
stat -c %s evidence.tgz
cat evidence.tgz
read ack
test "$ack" = verified
unlink {spec['file']}
"""
    with (dest/'live.log').open('xb') as log,subprocess.Popen([*SSH,cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log) as proc:
        try:
            proc.stdin.write(bundle)
            with (HIST/'traces'/spec['file']).open('rb') as trace: shutil.copyfileobj(trace,proc.stdin,2**20)
            proc.stdin.flush()
            n=int(proc.stdout.readline())
            assert 0<n<2**20
            blob=proc.stdout.read(n)
            assert len(blob)==n
            (dest/'evidence.tgz').write_bytes(blob)
            result=check(blob,model,plan)
            save(report/(model+'.json'),result)
            proc.stdin.write(b'verified\n')
            proc.stdin.close()
            assert proc.wait(timeout=60)==0
        finally:
            if not proc.stdin.closed: proc.stdin.close()


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--audit-only',action='store_true')
    if parser.parse_args().audit_only:
        for model in ('qwen7b','smollm17'):
            folder=RAW/model
            result=verify((folder/'evidence.tgz').read_bytes(),model,read(folder/'manifest.json'))
            save(REPORT/(model+'.json'),result)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(replay,['qwen7b','smollm17']))
