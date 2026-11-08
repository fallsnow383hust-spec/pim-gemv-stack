"""Bounded serial build of independent 4/5-level binaries from frozen recipes."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shlex
import subprocess
import sys
import time

ROOT = Path('/dev/shm/pim-pt5-resume-20261108-v1')
OLD = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage537-scale-pilot-v1')
GIB = 1024**3
ATTEMPT = sys.argv[1] if len(sys.argv)>1 else 'initial'
assert ATTEMPT in ('initial','include-fix','link-fix')


def write(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n')


def children(pid):
    result = {pid}
    # Repeat the bounded /proc relation until the descendants stop growing.
    while True:
        before = len(result)
        for p in Path('/proc').iterdir():
            if not p.name.isdigit() or int(p.name) in result:
                continue
            try:
                if int((p/'stat').read_text().split(') ',1)[1].split()[1]) in result:
                    result.add(int(p.name))
            except (OSError,ValueError):
                pass
        if len(result)==before:
            return result


def run(label, argv, cwd, seconds=180):
    folder=ROOT/'build-evidence'/ATTEMPT/label
    folder.mkdir(parents=True, exist_ok=False)
    start=time.monotonic(); samples=[]
    with (folder/'output.log').open('wb') as log:
        p=subprocess.Popen(argv,cwd=cwd,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
        ticks=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()[19]
        failure=None
        while p.poll() is None:
            rss=0; swap=0
            for pid in children(p.pid):
                try:
                    rows=Path(f'/proc/{pid}/status').read_text().splitlines()
                except FileNotFoundError:
                    continue
                for row in rows:
                    if row.startswith('VmRSS:'):rss+=int(row.split()[1])*1024
                    if row.startswith('VmSwap:'):swap+=int(row.split()[1])*1024
            mem=int(next(s.split()[1] for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:')))*1024
            used=sum(q.stat().st_size for q in ROOT.rglob('*') if q.is_file())
            samples.append(dict(t=time.time(),rss=rss,swap=swap,mem_available=mem,task_files=used))
            if mem<32*GIB or rss+used>GIB or swap or used>256*1024**2 or time.monotonic()-start>seconds:
                failure='build resource or deadline guard'
                now=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()
                if now[19]!=ticks or int(now[2])!=p.pid or int(now[3])!=p.pid:
                    raise RuntimeError('identity changed; no signal issued')
                os.killpg(p.pid,15)
                try:p.wait(timeout=10)
                except subprocess.TimeoutExpired:raise RuntimeError('owned build did not exit after SIGTERM')
                break
            time.sleep(.5)
        code=p.wait()
    result=dict(argv=argv,returncode=code,error=failure,seconds=time.monotonic()-start,pid=p.pid,start_ticks=ticks,samples=samples)
    write(folder/'result.json',result)
    if failure or code:
        raise RuntimeError(f'{label}: rc={code}, {failure}')


def main():
    os.sched_setaffinity(0,{8})
    os.nice(10)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_AS,(GIB,GIB))
    start=time.monotonic()
    manifest=json.loads((ROOT/'source-manifest.json').read_text())
    for rel, meta in manifest.items():
        assert hashlib.sha256((ROOT/'source'/rel).read_bytes()).hexdigest()==meta['output_sha256'],rel
    commands=subprocess.run(['ninja','-C',str(OLD/'release'),'-t','commands','pim_ooo'],capture_output=True,text=True,check=True).stdout.splitlines()
    old_mmu='/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage534-validation-r1/new-champsim/pim_mmu'
    old_native=str(OLD/'source/native/champsim_stage3')
    for levels in (4,5):
        build=ROOT/f'build-{levels}-{ATTEMPT}';build.mkdir(exist_ok=False)
        # Existing generated zero-module declarations are immutable build inputs.
        objects={}; built=[]
        for index,line in enumerate(commands):
            if ' -c ' not in line:continue
            argv=shlex.split(line)
            src=argv[argv.index('-c')+1]
            old_obj=argv[argv.index('-o')+1]
            obj=build/(f'{index:02d}-'+Path(src).stem+'.o')
            argv=[s.replace(old_mmu,str(ROOT/'source/native/mmu')).replace(old_native,str(ROOT/'source/native/champsim_stage3')) for s in argv]
            argv.insert(1,f'-DPIM_PAGE_TABLE_LEVELS={levels}')
            for flag,value in [('-o',str(obj)),('-MT',str(obj)),('-MF',str(obj)+'.d')]:
                argv[argv.index(flag)+1]=value
            run(f'pt{levels}-{index:02d}-{Path(src).stem}',argv,OLD/'release')
            objects[old_obj]=str(obj);built.append(str(obj))
            if time.monotonic()-start>1800:raise TimeoutError('30-minute build budget')
        # Link every rebuilt object directly, so no library can retain a 4-level ABI.
        link=shlex.split(next(s for s in commands if ' -o pim_ooo ' in s)[5:-5])
        flags=[]
        skip=False
        for s in link[1:]:
            if skip:skip=False;continue
            if s=='-o':skip=True;continue
            if s in objects or s=='libactual_champsim_core.a' or s.startswith('-Wl,--dependency-file='):continue
            flags.append(s)
        binary=build/'pim_ooo'
        run(f'pt{levels}-link',[link[0],*built,*flags,'-o',str(binary)],OLD/'release')
        fd=os.memfd_create(f'pt{levels}-test-executable')
        os.write(fd,binary.read_bytes());os.fchmod(fd,0o700)
        # /dev/shm is noexec. The child opens its parent's exact descriptor read-only.
        executable=f'/proc/{os.getpid()}/fd/{fd}'
        try:
            run(f'pt{levels}-layout-tests',[executable,'--layout-self-test'],build)
            if levels==4:run('pt4-regression-tests',[executable,'--self-test'],build)
        finally:os.close(fd)
        write(build/'binary.json',dict(levels=levels,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),bytes=binary.stat().st_size))
    write(ROOT/'build-complete.json',dict(status='built_layout_and_four_level_regression_passed',seconds=time.monotonic()-start))


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        write(ROOT/f'build-failure-{ATTEMPT}.json',dict(time=time.time(),error=repr(exc)))
        raise
