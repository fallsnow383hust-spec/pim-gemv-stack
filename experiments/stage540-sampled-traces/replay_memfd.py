"""Bounded Linux replay using only anonymous RAM files for new inputs/outputs.

The executable and (for 1.7B) original full-model layout are read-only. This
script creates no persistent files, changes no system parameters, and starts
exactly one foreground simulation. The caller saves all evidence on Windows.
"""
import gzip
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import time

ROOT=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
BINARY=ROOT/'stage537-scale-pilot-v1/release/pim_ooo'
BINARY_SHA='97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739'
MMU=ROOT/'stage536-smollm17-pilot-v1/smollm2-17b/mmu.cfg'
MMU_SHA='2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2'
LAYOUT=ROOT/'stage536-smollm17-pilot-v1/smollm2-17b/layout.json'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(pid=None):
    result={'disk_free_bytes':shutil.disk_usage(ROOT).free,'processes':{}}
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):result['available_memory_bytes']=int(line.split()[1])*1024
    for target in (os.getpid(),pid):
        if target is None:continue
        values={}
        try:
            for line in Path(f'/proc/{target}/status').read_text().splitlines():
                if line.startswith(('VmRSS:','VmSwap:','VmSize:')):values[line.split(':')[0]]=int(line.split()[1])*1024
        except FileNotFoundError:continue
        result['processes'][str(target)]=values
    return result


def guard(s):
    if s['available_memory_bytes']<32*1024**3:raise RuntimeError('MemAvailable below 32 GiB')
    if sum(p.get('VmRSS',0) for p in s['processes'].values())>=8*1024**3:raise RuntimeError('aggregate RSS reached 8 GiB')
    if any(p.get('VmSwap',0) for p in s['processes'].values()):raise RuntimeError('process swap detected')


def identity(pid):
    stat=Path(f'/proc/{pid}/stat').read_text().split(') ',1)[1].split()
    return dict(pid=pid,start_ticks=int(stat[19]),pgid=os.getpgid(pid),sid=os.getsid(pid),
                command=Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode())


def read_fd(fd,cap):
    if os.fstat(fd).st_size>cap:raise RuntimeError('RAM result/log cap exceeded')
    os.lseek(fd,0,os.SEEK_SET)
    with os.fdopen(os.dup(fd),'rb') as stream:return stream.read(cap+1)


def main():
    started=time.monotonic();proc=None;child=None;fds=[];samples=[]
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_AS,(12*1024**3,12*1024**3))
    signal.alarm(420)
    spec=json.loads(sys.stdin.buffer.readline(128*1024))
    assert spec['model'] in ('smollm17','qwen7b')
    assert spec['case'] in ('baseline','pim_l1','pim_stlb','pc_role_stride')
    assert spec['cpu'] in (2,6) and 1<=spec['seconds']<=180
    os.sched_setaffinity(0,{spec['cpu']})
    assert digest(BINARY)==BINARY_SHA and digest(MMU)==MMU_SHA
    before=snapshot();guard(before);samples.append(before)
    config=spec['config']
    assert config['pim']['pim_address_mode']=='full_pages'
    assert config['physical_layout'].get('manifest_out','')==''
    if spec['model']=='smollm17':assert config['physical_layout']['manifest_in']==str(LAYOUT)
    else:assert config['physical_layout']==dict(policy='champsim',seed=None)
    assert config['simulation']['summary_only'] is True
    def memfile(name):
        fd=os.memfd_create(name);fds.append(fd);return fd
    compressed=memfile('stage540-compressed-input')
    sha=hashlib.sha256();received=0
    while True:
        block=sys.stdin.buffer.read(65536)
        if not block:break
        received+=len(block)
        assert received<=128*1024**2
        sha.update(block);os.write(compressed,block)
    assert sha.hexdigest()==spec['trace_sha256'] and received==spec['trace_bytes']
    os.lseek(compressed,0,os.SEEK_SET)
    trace=memfile('stage540-plain-input');plain_bytes=0
    with os.fdopen(os.dup(compressed),'rb') as source,gzip.GzipFile(fileobj=source) as data:
        while True:
            block=data.read(65536)
            if not block:break
            plain_bytes+=len(block);assert plain_bytes<=1024**3
            os.write(trace,block)
    os.close(compressed);fds.remove(compressed)
    cfg=memfile('stage540-config');os.write(cfg,json.dumps(config).encode())
    output=memfile('stage540-result');log=memfile('stage540-log')
    argv=[str(BINARY),f'/proc/self/fd/{cfg}',str(MMU),f'/proc/self/fd/{trace}',f'/proc/self/fd/{output}']
    env=os.environ.copy()
    env['PIM_HOST_ASYNC_TRACE']='0';env['PIM_HOST_TYPED_TRACE']='0'
    env['OMP_NUM_THREADS']='1';env['OPENBLAS_NUM_THREADS']='1'
    result=dict(schema='stage540-memfd-replay-v1',status='failed',model=spec['model'],case=spec['case'],
                sample=spec['sample'],server_files_created=0,binary_sha256=BINARY_SHA,mmu_sha256=MMU_SHA,
                trace_sha256=spec['trace_sha256'],trace_bytes=received,plain_trace_bytes=plain_bytes,
                config=config,before=before,argv=argv,
                limits=dict(rss_gib=8,address_space_gib=12,available_memory_gib=32,swap_bytes=0,
                            persistent_server_storage_bytes=0,seconds=spec['seconds']),
                disk_policy='No persistent server output; disk free is observed, no previous campaign disk threshold is lowered.')
    try:
        guard(snapshot())
        run_started=time.monotonic()
        proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                              pass_fds=(cfg,trace,output),start_new_session=True,env=env,cwd=str(ROOT))
        child=identity(proc.pid);result['process_identity']=child
        while proc.poll() is None:
            s=snapshot(proc.pid);guard(s);samples.append(s)
            if time.monotonic()-run_started>spec['seconds']:raise TimeoutError('pilot replay wall budget reached')
            if os.fstat(log).st_size>2*1024**2 or os.fstat(output).st_size>16*1024**2:
                raise RuntimeError('RAM log/result cap exceeded')
            time.sleep(.5)
        result['returncode']=proc.returncode
        result['replay_seconds']=time.monotonic()-run_started
        if proc.returncode:raise RuntimeError(f'simulator exited {proc.returncode}')
        raw=read_fd(output,16*1024**2)
        result['output_sha256']=hashlib.sha256(raw).hexdigest()
        result['output']=json.loads(raw)
        assert result['output']['summary']['status']=='passed'
        result['status']='process_complete_pending_semantic_validation'
    except BaseException as exc:
        result['error']=repr(exc)
        if proc is not None and proc.poll() is None:
            now=identity(proc.pid)
            assert all(now[k]==child[k] for k in ('pid','start_ticks','pgid','sid','command'))
            os.killpg(child['pgid'],signal.SIGTERM)
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:os.killpg(child['pgid'],signal.SIGKILL);proc.wait(timeout=5)
        if proc is not None:result['returncode']=proc.returncode
    finally:
        result['log']=read_fd(log,2*1024**2).decode(errors='replace')
        result['resource_samples']=samples
        result['after']=snapshot()
        result['seconds']=time.monotonic()-started
        result['child_reaped']=proc is None or proc.poll() is not None
        for fd in fds:os.close(fd)
    print(json.dumps(result,separators=(',',':')))
    return 0 if result['status']=='process_complete_pending_semantic_validation' else 1


if __name__=='__main__':sys.exit(main())
