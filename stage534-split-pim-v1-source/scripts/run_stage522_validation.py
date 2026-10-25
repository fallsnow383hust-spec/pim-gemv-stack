#!/usr/bin/env python3
"""Bounded independent Stage522 build/contract gate. No formal replay launch."""
from __future__ import annotations
import argparse
import fcntl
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

sys.dont_write_bytecode = True
import run_stage518_rootcause as diag

BASE = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
SOURCE = Path(__file__).resolve().parents[1]
OLD = BASE/'stage518-rootcause-v1'
V2 = BASE/'stage520-host-opt-v2'
MMU = BASE/'stage513-fastmap-source-v1/configs/stage510_decode_mmu.cfg'
DEPS = '/home/xfy/projects/ChampSim/vcpkg_installed/x64-linux'
GIB = 1024**3
FLAGS = dict(PIM_HOST_ASYNC_TRACE='1', PIM_HOST_TYPED_TRACE='1', PIM_HOST_FAST_STATS='1')
ROOT = None
START = time.monotonic()

def read(p): return json.loads(Path(p).read_text())
def stamp(): return time.strftime('%Y-%m-%dT%H:%M:%S%z')
def require(ok, msg):
    if not ok: raise RuntimeError(msg)
def write(p, obj):
    p = Path(p); tmp = p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True)+'\n'); tmp.replace(p)
def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1024**2), b''): h.update(block)
    return h.hexdigest()
def footprint(p):
    if p.is_symlink() or p.is_file(): return p.lstat().st_size
    return sum((Path(d)/n).lstat().st_size for d, dirs, files in os.walk(p, followlinks=False) for n in dirs+files)
def guard():
    roots = [p for p in BASE.iterdir() if p.name.startswith(('stage518','stage519','stage520','stage521','stage522'))]
    used = sum(footprint(p) for p in roots); free = shutil.disk_usage(BASE).free
    mem = next(int(x.split()[1])*1024 for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))
    data = dict(at=stamp(), free_disk_gib=free/GIB, combined_new_gib=used/GIB, available_memory_gib=mem/GIB)
    write(ROOT/'resources-current.json',data)
    require(free >= 120*GIB and used < 12*GIB and mem >= 12*GIB,'resource limit: '+str(data))
    require(time.monotonic()-START < 5400,'90-minute validation controller cap')
    return data
def limits():
    resource.setrlimit(resource.RLIMIT_AS,(16*GIB,16*GIB))
    resource.setrlimit(resource.RLIMIT_FSIZE,(512*1024**2,512*1024**2))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
def stop(p):
    if p.poll() is None:
        os.killpg(p.pid,signal.SIGTERM)
        try: p.wait(timeout=5)
        except subprocess.TimeoutExpired: os.killpg(p.pid,signal.SIGKILL); p.wait()
def run(command, folder, name, env=None, cap=1200, memory_limit=True):
    guard(); began=time.monotonic()
    command=['taskset','-c','6,7',*map(str,command)]
    with (folder/(name+'.log')).open('x') as log:
        p=subprocess.Popen(command,stdout=log,stderr=log,stdin=subprocess.DEVNULL,
            start_new_session=True,env=dict(os.environ,**(env or FLAGS)),preexec_fn=limits if memory_limit else None)
        write(ROOT/'state.json',dict(status='running',phase=name,at=stamp(),controller_pid=os.getpid(),pid=p.pid))
        write(folder/(name+'.process.json'),dict(pid=p.pid,pgid=p.pid,command=command,at=stamp()))
        try:
            while p.poll() is None:
                guard(); require(time.monotonic()-began < cap,name+' timeout'); time.sleep(5)
            require(p.returncode == 0,name+' failed: '+str(p.returncode))
        finally: stop(p)
    print(name+' passed',flush=True)
def worker():
    with (ROOT/'worker.lock').open('x') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(read(ROOT/'state.json')['status']=='launching','refuse duplicate worker')
        def interrupted(n,_): raise InterruptedError('signal '+str(n))
        signal.signal(signal.SIGTERM,interrupted); signal.signal(signal.SIGINT,interrupted)
        try:
            guard()
            protected=read(V2/'protected-before.json')
            for rel, value in read(V2/'manifest.json')['source_hashes'].items():
                protected[str(BASE/'stage520-host-opt-v2-source'/rel)]=value
            protected[str(V2/'validation/native-release/pim_ooo')]='54d9c6cd17586348d3a6a90d2cac5ab5b8fa36c68f622d697eeb652126afc39a'
            require(all(sha(p)==v for p,v in protected.items()),'protected inputs mismatch')
            write(ROOT/'protected-before.json',protected)
            sources={str(p.relative_to(SOURCE)):sha(p) for p in SOURCE.rglob('*') if p.is_file()}
            write(ROOT/'source-hashes.json',sources)
            previous=BASE/'stage522-baseaddr-v2-validation-a1'
            previous_source=BASE/'stage522-baseaddr-v2-source'
            previous_hashes=read(previous/'source-hashes.json')
            require(all(sha(previous_source/p)==h for p,h in previous_hashes.items()),'v2 source changed')
            changed=[p for p,h in previous_hashes.items() if sha(SOURCE/p)!=h]
            allowed=['EXPERIMENT_CONTRACT.json','native/champsim_stage3/stage522_metrics.h',
                     'native/champsim_stage3/tests.cc','scripts/run_stage522_validation.py']
            require(set(changed)==set(allowed),'unexpected v3 source differences: '+str(changed))
            require(set(sources)-set(previous_hashes)=={'native/champsim_stage3/stage522_metrics_probe.cc'},'unexpected added source')
            for p,h in previous_hashes.items(): protected[str(previous_source/p)]=h
            previous_binary=Path(read(previous/'validation.json')['binary'])
            protected[str(previous_binary)]=read(previous/'validation.json')['binary_sha256']
            write(ROOT/'protected-before.json',protected)
            write(ROOT/'repair-scope.json',dict(changed=changed,added=list(set(sources)-set(previous_hashes)),
                no_mmu_or_policy_or_replay_change=True,old_failure='JSON type_error 306 on first nonempty role'))
            probe=SOURCE/'native/champsim_stage3/stage522_metrics_probe.cc'
            # Angle-bracket include selected by -I: deliberately reproduce the exact old header.
            for label,headers in [('old',previous_source),('fixed',SOURCE)]:
                exe=ROOT/('metrics-probe-'+label)
                run(['c++','-std=c++17','-Wall','-Wextra','-Werror',
                     '-fsanitize=address,undefined','-fno-omit-frame-pointer',
                     '-I'+str(headers/'native/champsim_stage3'),'-I'+str(headers/'native/mmu'),
                     '-I'+DEPS+'/include',probe,'-o',exe],ROOT,'build-metrics-probe-'+label)
                run([exe,*(['expect-old-null-error'] if label=='old' else [])],ROOT,
                    'test-metrics-probe-'+label,memory_limit=False)
            shutil.copytree(OLD/'validation/champsim',ROOT/'champsim')
            shutil.copytree(SOURCE/'native/mmu',ROOT/'champsim/pim_mmu',dirs_exist_ok=True)
            for mode,sanitize in [('release','OFF'),('asan','ON')]:
                dest=ROOT/('mmu-'+mode)
                run(['cmake','-S',SOURCE/'native/mmu','-B',dest,'-DCMAKE_BUILD_TYPE=RelWithDebInfo','-DPIM_MMU_SANITIZE='+sanitize],ROOT,'configure-mmu-'+mode)
                run(['cmake','--build',dest,'-j','2'],ROOT,'build-mmu-'+mode)
                run(['ctest','--test-dir',dest,'--output-on-failure'],ROOT,'test-mmu-'+mode,memory_limit=mode!='asan')
            dest=ROOT/'native-release'
            run(['cmake','-S',SOURCE/'native/champsim_stage3','-B',dest,'-DCMAKE_BUILD_TYPE=Release',
                 '-DCHAMPSIM_ROOT='+str(ROOT/'champsim'),'-DCHAMPSIM_DEPS='+DEPS],ROOT,'configure-native')
            run(['cmake','--build',dest,'-j','2'],ROOT,'build-native')
            run(['ctest','--test-dir',dest,'--output-on-failure'],ROOT,'test-native')
            binary=dest/'pim_ooo'
            run([sys.executable,SOURCE/'scripts/run_stage511_suite.py','probe','--old-binary',V2/'validation/native-release/pim_ooo',
                 '--binary',binary,'--profile',SOURCE/'configs/stage510_decode_baseline.json','--mmu',MMU,
                 '--output',ROOT/'legacy-policy-equality'],ROOT,'legacy-policy-equality')
            for new in (ROOT/'legacy-policy-equality').glob('*.new.json'):
                require(read(new)==read(new.with_name(new.name.replace('.new.','.old.'))),'legacy full JSON changed')
            prefix=BASE/'stage520-host-opt-v1/deepseek-diagnostics/prefix.jsonl.gz'
            require(prefix.is_file(),'existing bounded diagnostic prefix missing')
            equality=[]
            for case in ('baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc','pc_role_stride'):
                folder=ROOT/case; folder.mkdir()
                cfg=read(OLD/'deepseek/config.json')
                cfg['pim'].update(pim_address_mode='matrix_base_vector',stage522_diagnostics=True)
                if case.startswith('pim_'): cfg['pim'][{'pim_l1':'pim_perfect_l1','pim_stlb':'pim_perfect_stlb','pim_pwc':'pim_perfect_pwc'}[case]]=True
                if case.startswith('pte_'):
                    level=case[4:]; cfg['pim'].update(pim_all_pte_hit=level,pim_all_pte_hit_latency=cfg['memory_hierarchy'][level]['hit_latency'])
                if case=='pc_role_stride': cfg['translation_prefetch'].update(policy='pc_role_stride',scope='pim',distance=1)
                write(folder/'config.json',cfg)
                for mode,env in [('typed',FLAGS),('sync',dict(FLAGS,PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0'))]:
                    run([binary,folder/'config.json',MMU,prefix,folder/(mode+'.json')],folder,mode,env=env)
                a=read(folder/'typed.json'); b=read(folder/'sync.json')
                require(a==b,'typed/sync mismatch: '+case)
                require(a==read(previous/case/'typed.json'),'v2/v3 diagnostic prefix JSON changed: '+case)
                diag.check_diagnostics(a['summary'])
                equality.append(dict(case=case,sha256=sha(folder/'typed.json'),all_json_equal=True))
            require(all(sha(p)==v for p,v in protected.items()),'protected files changed')
            require(all(sha(SOURCE/p)==v for p,v in sources.items()),'source changed during validation')
            write(ROOT/'validation.json',dict(status='passed',binary=str(binary),binary_sha256=sha(binary),
                legacy_policy_equality=True,new_mmu_and_native_contracts=True,mmu_asan_ubsan=True,
                typed_sync_prefix_equality=equality,diagnostic_prefix_not_formal_8_plus_32=True,
                previous_v2_all_eight_prefix_json_equal=True,old_nonempty_role_error_reproduced=True,
                fixed_nonempty_role_asan_ubsan_passed=True,reporting_only_repair=True,
                protected_file_count=len(protected),originals_unchanged=True,at=stamp()))
            write(ROOT/'state.json',dict(status='passed',phase='validation_complete',at=stamp(),controller_pid=os.getpid()))
        except BaseException as e:
            write(ROOT/'state.json',dict(status='failed',at=stamp(),error=str(e),controller_pid=os.getpid()))
            raise
def main():
    global ROOT
    parser=argparse.ArgumentParser(); parser.add_argument('--root',required=True); parser.add_argument('--worker',action='store_true')
    args=parser.parse_args(); ROOT=BASE/args.root
    require(ROOT.parent==BASE and ROOT.name.startswith('stage522-'),'root outside Stage522 scope')
    if args.worker: worker(); return
    ROOT.mkdir(exist_ok=False); guard()
    write(ROOT/'state.json',dict(status='launching',at=stamp()))
    with (ROOT/'launcher.log').open('x') as log:
        proc=subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve()),'--root',ROOT.name,'--worker'],
            stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    print(json.dumps(dict(status='launched',controller_pid=proc.pid,root=str(ROOT))))
if __name__=='__main__': main()
