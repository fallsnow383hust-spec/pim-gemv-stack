"""Isolated, finite Pin/address-space gate. Never loads a model or old trace."""
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import time

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent
PIN = Path('/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin')
TOOL = BASE/'stage513-source-v1/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so'
GIB = 2**30


def write(name, value):
    p=ROOT/name
    p.write_text(json.dumps(value,indent=2)+'\n')


def proc(pid):
    p=Path('/proc')/str(pid)
    try:
        stat=(p/'stat').read_text().split(') ',1)[1].split()
        status={k:int(v.split()[0])*1024 for k,v in
                (line.split(':',1) for line in (p/'status').read_text().splitlines())
                if k in ['VmRSS','VmSize','VmPeak','VmSwap']}
        return dict(pid=pid,start_ticks=int(stat[19]),pgid=int(stat[2]),sid=int(stat[3]),
                    command=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace'),**status)
    except (FileNotFoundError,ProcessLookupError):
        return None


def resources(cg):
    mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()
         if l.startswith(('MemAvailable:','MemTotal:'))}
    ps=[s for pid in (cg/'cgroup.procs').read_text().split() if (s:=proc(int(pid)))]
    return dict(time=time.time(),processes=ps,mem=mem,
                memory_current=int((cg/'memory.current').read_text()),
                swap_current=int((cg/'memory.swap.current').read_text()),
                events=(cg/'memory.events').read_text())


def job(name,argv,cg,timeout=30):
    d=ROOT/name;d.mkdir(exist_ok=False)
    with (d/'stdout.txt').open('xb') as out,(d/'stderr.txt').open('xb') as err:
        p=subprocess.Popen([str(x) for x in argv],stdout=out,stderr=err,stdin=subprocess.DEVNULL,start_new_session=True)
        first=proc(p.pid)
        if first is None:raise RuntimeError('child vanished before identity capture')
        assert first['pgid']==first['sid']==p.pid
        result=dict(command=[str(x) for x in argv],identity=first,started=time.time(),samples=[])
        (d/'launch.json').write_text(json.dumps(result,indent=2)+'\n')
        failure=None
        try:
            while p.poll() is None:
                r=resources(cg);result['samples'].append(r)
                assert r['swap_current']==0 and all(s.get('VmSwap',0)==0 for s in r['processes']), 'swap'
                assert r['mem']['MemAvailable']>=32*GIB,'MemAvailable reserve'
                assert sum(s.get('VmRSS',0) for s in r['processes'])<8*GIB,'RSS cap'
                assert time.time()-result['started']<timeout,'job deadline'
                time.sleep(.1)
            result['returncode']=p.returncode
        except Exception as e:
            failure=str(e)
            identity=proc(p.pid)
            if identity and identity['start_ticks']==first['start_ticks'] and identity['pgid']==p.pid:
                os.killpg(p.pid,signal.SIGTERM)
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    identity=proc(p.pid)
                    if identity and identity['start_ticks']==first['start_ticks'] and identity['pgid']==p.pid:
                        os.killpg(p.pid,signal.SIGKILL)
                    p.wait(timeout=3)
            result['returncode']=p.returncode;result['failure']=failure
        result['ended']=time.time()
        result['stdout']=(d/'stdout.txt').read_text(errors='replace')[-6000:]
        result['stderr']=(d/'stderr.txt').read_text(errors='replace')[-6000:]
        (d/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    assert ROOT.name=='qwen32b-capture-20261102-v1'
    lock=os.open(ROOT/'pin-gate.once',os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(lock)
    os.sched_setaffinity(0,{2})
    assert resource.getrlimit(resource.RLIMIT_AS)==(128*GIB,128*GIB)
    cgline=[x for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::')][0]
    cg=Path('/sys/fs/cgroup')/cgline[3:].lstrip('/')
    limits={n:(cg/n).read_text().strip() for n in ['memory.max','memory.high','memory.swap.max']}
    assert limits=={'memory.max':str(7*GIB),'memory.high':str(6*GIB),'memory.swap.max':'0'},limits
    write('pin-gate-cgroup.json',dict(path=str(cg),limits=limits,controller=proc(os.getpid()),before=resources(cg)))
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [PIN,TOOL]}
    assert hashes[str(PIN)]=='ad8d05780cbd77bd1fee2503c6797c78193a79f37f5dd6ec386804c5fffec323'
    assert hashes[str(TOOL)]=='742e9a1daa986d58799476a2854603286e8a38795ff02915cc3ec95814bb1616'
    argv=[PIN,'-t',TOOL,'-native_boundaries','1','-t','1000000',
          '-o',ROOT/'probe-native.jsonl','-marker_output',ROOT/'probe-markers.jsonl','--','/bin/sleep','2']
    first=job('pin-startup-128g',argv,cg)
    if first['returncode']!=0 or first.get('failure'):
        write('pin-gate-result.json',dict(status='failed',reason='Pin startup under approved finite AS rejected',tool_hashes=hashes,result=first))
        return 2
    source=ROOT/'reserve_probe.c'
    source.write_text('#include <sys/mman.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <unistd.h>\nint main(void){size_t n=(size_t)64*1024*1024*1024;void*p=mmap(0,n,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);if(p==MAP_FAILED){perror("mmap");return 2;}printf("reserved_bytes=%zu address=%p\\n",n,p);fflush(stdout);sleep(2);return munmap(p,n)!=0;}\n')
    build=job('reserve-build',['gcc','-O2',source,'-o',ROOT/'reserve-probe'],cg)
    assert build['returncode']==0,'tiny probe compile failure'
    second_argv=argv[:argv.index('--')]+['--',ROOT/'reserve-probe']
    second_argv[second_argv.index('-o')+1]=ROOT/'reserve-native.jsonl'
    second_argv[second_argv.index('-marker_output')+1]=ROOT/'reserve-markers.jsonl'
    second=job('pin-with-64g-va',second_argv,cg)
    ok=second['returncode']==0 and not second.get('failure') and 'reserved_bytes=68719476736' in second['stdout']
    write('pin-gate-result.json',dict(status='passed' if ok else 'failed',tool_hashes=hashes,
        scope='Pin startup plus 64 GiB PROT_NONE address reservation only; no model, residency or numeric certification',
        startup=first,reservation=second,after=resources(cg)))
    return 0 if ok else 2


if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as e:
        write('pin-gate-failure.json',dict(error=repr(e),at=time.time()))
        raise
