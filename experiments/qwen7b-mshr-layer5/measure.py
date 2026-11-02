"""One isolated Stage541-compatible layer-5 run. Inputs and outputs live in tmpfs."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time

ROOT = Path('/dev/shm/pim-qwen7b-mshr-l005-20261102-v1')
ARCHIVE = Path('/dev/shm/pim-stage541-20261029-v1')
BASE = ARCHIVE / 'runs/qwen7b-layer-005-w1-baseline'
FROZEN = 'a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe'
GIB = 1024 ** 3


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    tmp.replace(path)


def sample():
    cg = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')
    mem = int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0]) * 1024
    used = int((cg/'memory.current').read_text())
    ram = sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file())
    assert (cg/'memory.swap.max').read_text().strip() == '0' and int((cg/'memory.swap.current').read_text()) == 0
    assert mem >= 32*GIB and ram < GIB//2 and used+ram < 8*GIB, (mem,used,ram)
    return dict(available=mem, service_memory=used, ram=ram)


def main():
    slots = int(sys.argv[1]); mode = sys.argv[2]
    assert slots in (4,16,1088) and mode in ('frozen','observer')
    dst = ROOT / f'{mode}-{slots}'
    dst.mkdir(exist_ok=False)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_AS,(12*GIB,12*GIB))
    original = read(BASE/'result.json')
    cfg = BASE/'config.json'
    settings = read(ARCHIVE/'qwen7b-settings.json')
    mmu = Path(settings['mmu'])
    assert sha(cfg)==original['config_sha256'] and sha(mmu)==original['mmu_sha256']
    source=mmu.read_text(); assert source.splitlines().count('l1_mshrs 4')==1
    (dst/'mmu.cfg').write_text(source.replace('l1_mshrs 4\n',f'l1_mshrs {slots}\n'))
    frozen=ARCHIVE/'pim_ooo-stream'; assert sha(frozen)==FROZEN
    exe=frozen if mode=='frozen' else ROOT/'observer'
    exe_sha=sha(exe)
    if mode=='observer': assert read(ROOT/'observer-build.json')['sha256']==exe_sha
    trace=ROOT/'input.jsonl.gz'
    assert trace.stat().st_size==191608582
    with gzip.open(trace,'rb') as f: header=json.loads(f.readline())
    job=read(BASE/'job.json'); assert all(header['sampling_unit'][k]==job[k] for k in ('begin','end','warmup_begin','warmup_layers','expected_pim'))
    env=dict(os.environ,PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    fd=os.memfd_create('qwen7b-mshr-replay'); os.fchmod(fd,0o700)
    with exe.open('rb') as src,os.fdopen(os.dup(fd),'wb') as dest: shutil.copyfileobj(src,dest)
    start=time.monotonic(); p=None; sim=None
    stats=dict(samples=0,min_available=2**63,peak_service_memory=0,peak_ram=0)
    result=dict(slots=slots,mode=mode,started_utc=time.strftime('%FT%TZ',time.gmtime()),binary_sha256=exe_sha,
                original_config_sha256=sha(cfg),mmu_sha256=sha(dst/'mmu.cfg'),archived_input_sha256='119295b039fcf54881d81654cf6eb99a689a122d86e82279419ae2a7173858b7',job=job)
    try:
        sample()
        with (dst/'sim.log').open('wb') as log, (dst/'gzip.log').open('wb') as gzlog:
            p=subprocess.Popen(['taskset','-c','2','gzip','-dc',str(trace)],stdout=subprocess.PIPE,stderr=gzlog,env=env)
            sim=subprocess.Popen(['taskset','-c','6',f'/proc/self/fd/{fd}',str(cfg),str(dst/'mmu.cfg'),'-',str(dst/'output.json')],stdin=p.stdout,stdout=log,stderr=log,env=env,pass_fds=(fd,))
            p.stdout.close()
            while sim.poll() is None or p.poll() is None:
                assert sim.poll() in (None,0) and p.poll() in (None,0),'replay/producer exited early'
                s=sample(); stats['samples']+=1; stats['min_available']=min(stats['min_available'],s['available'])
                stats['peak_service_memory']=max(stats['peak_service_memory'],s['service_memory']);stats['peak_ram']=max(stats['peak_ram'],s['ram'])
                assert time.monotonic()-start<3600 and (dst/'sim.log').stat().st_size<16*1024**2
                time.sleep(2)
        assert sim.returncode==p.returncode==0
        out=read(dst/'output.json')['summary']; m=out['measurement']; ref=read(BASE/'output.json')['summary']
        assert out['status']=='passed' and m['warmup_instructions']==4307759 and m['retired']==4307759 and m['pim_instructions']==227584
        assert m['translation_requests']==ref['measurement']['translation_requests'] and out['physical_layout']==ref['physical_layout']
        if slots==4: assert m==ref['measurement'] and out['cycles']==ref['cycles'],'observer baseline diverged'
        if slots==1088: assert m['mmu']['l1_mshr_full_cycles']==0,'capacity Oracle still binds'
        result.update(status='passed',cycles=m['cycles'],full_cycles=m['mmu']['l1_mshr_full_cycles'],stlb_full_cycles=m['mmu']['stlb_mshr_full_cycles'],
                      ptw_full_cycles=m['mmu']['ptw_queue_full_cycles'],warmup=m['warmup_instructions'],retired=m['retired'],pim=m['pim_instructions'],
                      walks=m['mmu']['demand_walks'],output_sha256=sha(dst/'output.json'))
    except BaseException as exc:
        result.update(status='failed',error=repr(exc));raise
    finally:
        for child in (sim,p):
            if child is not None and child.poll() is None: child.terminate(); child.wait(timeout=10)
        os.close(fd);result.update(resources=stats,elapsed=round(time.monotonic()-start,2));save(dst/'result.json',result)


if __name__=='__main__': main()
