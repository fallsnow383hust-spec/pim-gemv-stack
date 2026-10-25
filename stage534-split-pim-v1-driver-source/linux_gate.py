"""Guarded Linux build/unit/synthetic validation only; no workload experiments."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time

GIB=1024**3

def cumulative(root):
    total=0
    for child in root.iterdir():
        if not re.match(r'stage5(?:1[89]|[2-9][0-9])',child.name): continue
        if child.is_symlink(): continue
        if child.is_file(): total+=child.stat().st_size;continue
        for directory,dirs,files in os.walk(child,followlinks=False):
            for name in files:
                p=Path(directory)/name
                if not p.is_symlink(): total+=p.stat().st_size
    return total

def resources(root):
    mem={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()}
    return dict(disk_free=shutil.disk_usage(root).free,mem_available=mem['MemAvailable'],stage_storage=cumulative(root))

def check(row):
    assert row['disk_free']>=125*GIB,'125 GiB disk reserve'
    assert row['mem_available']>=16*GIB,'16 GiB MemAvailable reserve'
    assert row['stage_storage']<15.75*GIB,'15.75 GiB cumulative Stage518+ budget'

def process_rss(pgid):
    rows={};members={pgid}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            lines=(p/'status').read_text().splitlines()
            row={line.split(':')[0]:int(line.split()[1])*1024 for line in lines if line.startswith(('VmRSS:','VmSwap:'))}
            parent=next(int(line.split()[1]) for line in lines if line.startswith('PPid:'))
            rows[int(p.name)]=(parent,row)
            if os.getpgid(int(p.name))==pgid:members.add(int(p.name))
        except (OSError,ProcessLookupError,ValueError):pass
    while True:
        expanded=members|{pid for pid,(parent,_) in rows.items() if parent in members}
        if expanded==members:break
        members=expanded
    return tuple(sum(rows[pid][1].get(key,0) for pid in members if pid in rows) for key in ('VmRSS','VmSwap'))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--attempt',default='r1')
    p.add_argument('--asan',action='store_true');a=p.parse_args();root=a.root.resolve();project=root.parent
    assert project==Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927') and root.name.startswith('stage534-')
    logs=root/('logs-'+a.attempt);logs.mkdir(exist_ok=False)
    initial=resources(project);check(initial);(logs/'resources-before.json').write_text(json.dumps(initial,indent=2))
    records=[]
    inputs={}
    for directory in ('stage534-split-pim-v1-source','stage534-split-pim-v1-driver-source','stage533-bounded-pim-v1-source'):
        for path in sorted((root/directory).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts:
                inputs[str(path.relative_to(root))]=hashlib.sha256(path.read_bytes()).hexdigest()
    (logs/'inputs-sha256.json').write_text(json.dumps(inputs,indent=2))
    def run(name,cmd,timeout=1200):
        check(resources(project));start=time.monotonic();peak=0;last_guard=0;proc=None
        with (logs/(name+'.log')).open('x') as f:
            try:
                env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1:halt_on_error=1',UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1',PIM_HOST_ASYNC='0')
                proc=subprocess.Popen([str(x) for x in cmd],stdout=f,stderr=subprocess.STDOUT,start_new_session=True,env=env)
                while proc.poll() is None:
                    elapsed=time.monotonic()-start
                    assert elapsed<timeout,'command timeout'
                    rss,swap=process_rss(proc.pid);peak=max(peak,rss)
                    assert rss<12*GIB and swap==0,'process tree RAM/swap guard'
                    if elapsed-last_guard>=5: check(resources(project));last_guard=elapsed
                    time.sleep(.3)
                row=dict(name=name,command=[str(x) for x in cmd],returncode=proc.returncode,seconds=time.monotonic()-start,peak_tree_rss=peak)
                records.append(row);(logs/'commands.json').write_text(json.dumps(records,indent=2))
                print(json.dumps(row),flush=True)
                assert proc.returncode==0,name+' failed; see '+str(logs/(name+'.log'))
            except BaseException:
                if proc is not None and proc.poll() is None:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                raise
    source=root/'stage534-split-pim-v1-source';parent=root/'stage533-bounded-pim-v1-source'
    old_cs=project/'stage532-champsim-layout-v1/gate/champsim'
    deps=Path('/home/xfy/projects/ChampSim/vcpkg_installed/x64-linux')
    def prepare(src,label):
        cs=root/(label+'-champsim')
        if not cs.exists():
            cs.mkdir()
            for name in ('inc','src','prefetcher/no','replacement/lru'):shutil.copytree(old_cs/name,cs/name)
        shutil.copytree(src/'native/mmu',cs/'pim_mmu',dirs_exist_ok=True)
        run(label+'-patch',['python3',src/'scripts/apply_bounded_core.py',cs],60)
        return cs
    cs=prepare(source,'new')
    mode='asan' if a.asan else 'release';build=root/mode
    run(mode+'-configure',['cmake','-S',source/'native/champsim_stage3','-B',build,'-G','Ninja',
        '-DCHAMPSIM_ROOT='+str(cs),'-DCHAMPSIM_DEPS='+str(deps),'-DCMAKE_BUILD_TYPE='+('Debug' if a.asan else 'Release'),
        '-DPIM_STAGE3_SANITIZE='+('ON' if a.asan else 'OFF')])
    run(mode+'-build',['cmake','--build',build,'-j','2'])
    run(mode+'-ctest',['ctest','--test-dir',build,'--output-on-failure'],180)
    run(mode+'-split-gate',['python3',root/'stage534-split-pim-v1-driver-source/gate_split.py','--new',build/'pim_ooo',
        '--source',source,'--output',root/(mode+'-split-gate-'+a.attempt)],180)
    mb=root/(mode+'-mmu')
    run(mode+'-mmu-configure',['cmake','-S',source/'native/mmu','-B',mb,'-G','Ninja',
        '-DCMAKE_BUILD_TYPE='+('Debug' if a.asan else 'Release'),'-DPIM_MMU_SANITIZE='+('ON' if a.asan else 'OFF')])
    run(mode+'-mmu-build',['cmake','--build',mb,'-j','2'])
    run(mode+'-mmu-ctest',['ctest','--test-dir',mb,'--output-on-failure'],180)
    if not a.asan:
        pcs=prepare(parent,'parent');pb=root/'parent-release'
        run('parent-configure',['cmake','-S',parent/'native/champsim_stage3','-B',pb,'-G','Ninja',
            '-DCHAMPSIM_ROOT='+str(pcs),'-DCHAMPSIM_DEPS='+str(deps),'-DCMAKE_BUILD_TYPE=Release'])
        run('parent-build',['cmake','--build',pb,'-j','2'])
        run('legacy-gate',['python3',root/'stage534-split-pim-v1-driver-source/gate_local.py','--new',build/'pim_ooo',
            '--old',pb/'pim_ooo','--source',source,'--output',root/('legacy-gate-'+a.attempt)],180)
    final=resources(project);check(final)
    summary=dict(status='passed',mode=mode,resources_before=initial,resources_after=final,
        binary_sha256=hashlib.sha256((build/'pim_ooo').read_bytes()).hexdigest(),formal_experiments_started=False)
    (logs/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary),flush=True)

if __name__=='__main__':main()
