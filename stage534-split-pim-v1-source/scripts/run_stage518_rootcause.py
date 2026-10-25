#!/usr/bin/env python3
"""Bounded build/validation and five trace-reuse baseline diagnostic replays."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import time

import run_stage515_long_replay as common
import run_stage511_suite as suite

GIB = 1024**3
BASE = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
SOURCE = Path(__file__).resolve().parents[1]
PRIOR = BASE / 'stage516-leafcache-v1-validation'
MMU = BASE / 'stage513-fastmap-source-v1/configs/stage510_decode_mmu.cfg'
LOADS = ['atax-2048x3072', 'bicg-2048x3072', 'gesummv-2048', 'gesummv-4096']

def read(path):
    return json.loads(Path(path).read_text())

def write(path, value):
    path = Path(path)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    temp.replace(path)

def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def tree_bytes(path):
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file())

def guard(root):
    available = next(int(line.split()[1]) * 1024 for line in
                     Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))
    free = shutil.disk_usage(root).free
    used = tree_bytes(root) + tree_bytes(SOURCE)
    write(root / 'resources-current.json', {'at': stamp(), 'free_gib': free/GIB,
          'new_data_gib': used/GIB, 'available_memory_gib': available/GIB})
    require(free >= 120*GIB, 'disk reserve below 120 GiB')
    require(used < 12*GIB, 'new output budget reached 12 GiB')
    require(available >= 12*GIB, 'available RAM below 12 GiB')

def limits():
    resource.setrlimit(resource.RLIMIT_AS, (16*GIB, 16*GIB))
    resource.setrlimit(resource.RLIMIT_FSIZE, (GIB, GIB))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

def stop(proc):
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()

def checked(command, folder, name, root, timeout=3600, cap=True):
    guard(root)
    with (folder / (name+'.log')).open('x') as log:
        proc = subprocess.Popen([str(x) for x in command], stdout=log, stderr=log,
                                start_new_session=True, preexec_fn=limits if cap else None)
        write(folder / (name+'.process.json'), {'pid': proc.pid, 'command': [str(x) for x in command]})
        start = time.monotonic()
        try:
            while proc.poll() is None:
                guard(root)
                require(time.monotonic()-start < timeout, name+' timed out')
                time.sleep(5)
            require(proc.returncode == 0, f'{name} failed rc={proc.returncode}; see {log.name}')
        except BaseException:
            stop(proc)
            raise
    return time.monotonic()-start

def check_diagnostics(summary, capacity=4):
    output = {}
    for name, part in [('whole', summary), ('measurement', summary['measurement'])]:
        d = part['rootcause']; full = part['mmu']['l1_mshr_full_cycles']
        require(sum(d['congested_cycles_by_post_stlb_miss_holder_count']) == full, 'full mixture mismatch')
        holder_total = holder_full = stage_total = stage_full = 0
        for origin in ['cpu', 'pim', 'prefetch']:
            for stage, value in d['operation_stage_cycles'][origin].items():
                if stage not in ['l1_port_wait', 'l1_lookup', 'l1_mshr_wait']:
                    stage_total += value
                    stage_full += d['operation_stage_cycles_during_l1_congestion'][origin][stage]
            for path, r in d['requests_by_origin_and_final_path'][origin].items():
                h = d['holders_by_origin_and_final_path'][origin][path]
                holder_total += h['hold_cycles']['sum']; holder_full += h['hold_cycles_during_l1_congestion']['sum']
                for metric in [h['hold_cycles'], h['hold_cycles_during_l1_congestion'],
                               r['before_l1_miss'], r['l1_miss_wait'], r['after_acquire_or_merge']]:
                    require(sum(metric['log2_bins']) == metric['count'], 'histogram count mismatch')
                if path in ['stlb', 'pb', 'walk']:
                    require(r['before_l1_miss']['count'] == r['l1_miss_wait']['count'] ==
                            r['after_acquire_or_merge']['count'] == r['completed'], 'request phase counts')
                    require(r['service_sum'] == sum(r[k]['sum'] for k in
                            ['before_l1_miss', 'l1_miss_wait', 'after_acquire_or_merge']), 'request phase sum')
        require(holder_total == stage_total, 'holder stage residency mismatch')
        require(holder_full == stage_full == full*capacity, 'full slot-cycle mismatch')
        if not summary['ideal_translation_oracle'] and not summary['perfect_l1_counterfactual']:
            completed = sum(d['requests_by_origin_and_final_path'][o][p]['completed']
                            for o in ['cpu','pim'] for p in ['l1','stlb','pb','walk','fault_or_other'])
            require(completed == part['translation_responses'], 'CPU/PIM completion mismatch')
        output[name] = {'congested_cycles': full, 'holder_slot_cycles': holder_total,
                        'congested_holder_slot_cycles': holder_full}
    return output

def build(root):
    folder = root / 'validation'; folder.mkdir()
    require(common.digest(PRIOR/'native-release/pim_ooo') ==
            '5063e3f8bc4c5630a87a12acb56ca66bcfb5c6e21c58ce9e32a571adbaff09b7', 'prior binary changed')
    require(common.digest(MMU) == '2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2', 'MMU changed')
    shutil.copytree(PRIOR/'champsim', folder/'champsim')
    shutil.copytree(SOURCE/'native/mmu', folder/'champsim/pim_mmu', dirs_exist_ok=True)
    for mode, kind, sanitizer in [('release','Release','OFF'), ('sanitizers','Debug','ON')]:
        dest = folder/('mmu-'+mode)
        checked(['cmake','-S',SOURCE/'native/mmu','-B',dest,'-DCMAKE_BUILD_TYPE='+kind,
                 '-DPIM_MMU_SANITIZE='+sanitizer], folder, 'mmu-configure-'+mode, root)
        checked(['cmake','--build',dest,'-j','4'], folder, 'mmu-build-'+mode, root)
        checked(['ctest','--test-dir',dest,'--output-on-failure'], folder, 'mmu-test-'+mode, root,
                cap=(mode != 'sanitizers'))
    dest = folder/'native-release'
    checked(['cmake','-S',SOURCE/'native/champsim_stage3','-B',dest,'-DCMAKE_BUILD_TYPE=Release',
             '-DCHAMPSIM_ROOT='+str(folder/'champsim'),
             '-DCHAMPSIM_DEPS=/home/xfy/projects/ChampSim/vcpkg_installed/x64-linux'], folder, 'native-configure', root)
    checked(['cmake','--build',dest,'-j','4'], folder, 'native-build', root)
    checked(['ctest','--test-dir',dest,'--output-on-failure'], folder, 'native-test', root)
    binary = dest/'pim_ooo'
    checked([sys.executable,SOURCE/'scripts/run_stage511_suite.py','probe',
             '--old-binary',PRIOR/'native-release/pim_ooo','--binary',binary,
             '--profile',SOURCE/'configs/stage510_decode_baseline.json','--mmu',MMU,
             '--output',folder/'policy-equality'], folder, 'policy-equality', root)
    diagnostics = {}
    for path in (folder/'policy-equality').glob('*.new.json'):
        diagnostics[path.stem] = check_diagnostics(read(path)['summary'])
    write(folder/'diagnostics-validation.json', {'status':'passed','cases':diagnostics})
    write(folder/'validation.json', {'status':'passed','binary':str(binary),'binary_sha256':common.digest(binary),
          'mmu_sha256':common.digest(MMU),'legacy_json_equality':read(folder/'policy-equality/validation.json'),
          'diagnostics':'stage/holder/full-slot/request conservation and bounded histograms; drained boundary'})
    print('Validation passed: isolated release + sanitizers, native contracts, 9 legacy policy comparisons.', flush=True)
    return binary

def inputs(name):
    if name == 'deepseek':
        capture = BASE/'deepseek15-long-w8-m32-v1'
        old = BASE/'deepseek15-long-pim-only-v1/none'
        _, accepted = common.validate_capture(capture)
        trace_hash = accepted['mixed_trace_sha256']
    else:
        load = BASE/'scientific-stage517-v3'/name
        capture = load/'capture'; old = load/'replay/none'
        require(read(old/'state.json')['status'] == 'passed', name+' old replay failed')
        require(read(capture/'capture-validation.json')['status'] == 'passed', name+' capture failed')
        trace_hash = read(capture/'trace-hashes.json')['mixed-v12.jsonl.gz']
    return capture, old, trace_hash

def launch_case(name, cpu, binary, root):
    guard(root)
    capture, old, trace_hash = inputs(name)
    folder = root/name; folder.mkdir()
    shutil.copy2(old/'config.json', folder/'config.json')
    trace = capture/'mixed-v12.jsonl.gz'
    # Reuse accepted immutable traces. Record prior SHA plus current size and
    # mtime; don't re-read tens of GiB merely for a progress/status check.
    write(folder/'manifest.json', {'started_at':stamp(),'name':name,'trace':str(trace),
          'trace_sha256_previously_validated':trace_hash,'trace_bytes':trace.stat().st_size,
          'trace_mtime_ns':trace.stat().st_mtime_ns,'old_replay':str(old/'replay.json'),
          'config_sha256':common.digest(folder/'config.json'),'mmu_sha256':common.digest(MMU),
          'binary_sha256':common.digest(binary),'cpu':cpu,'warmup':8,'measured':32,
          'formal_steady_state_claim':False})
    command = ['/usr/bin/time','-v','-o',str(folder/'resources.txt'),'taskset','-c',str(cpu),
               str(binary),str(folder/'config.json'),str(MMU),str(trace),str(folder/'replay.json')]
    log = (folder/'replay.log').open('x')
    proc = subprocess.Popen(command,stdout=log,stderr=log,start_new_session=True,preexec_fn=limits)
    write(folder/'state.json', {'status':'running','pid':proc.pid,'cpu':cpu,'started_at':stamp()})
    write(folder/'process.json', {'pid':proc.pid,'command':command})
    print(name+': started',flush=True)
    return (name, folder, capture, old, proc, log, time.monotonic())

def summarize(part):
    d = part['rootcause']; holders = d['holders_by_origin_and_final_path']
    full_slots = sum(h[p]['hold_cycles_during_l1_congestion']['sum'] for h in holders.values() for p in h)
    paths = {}
    for path in ['stlb','pb','walk','fault_or_other']:
        count = sum(h[path]['hold_cycles']['count'] for h in holders.values())
        total = sum(h[path]['hold_cycles']['sum'] for h in holders.values())
        full = sum(h[path]['hold_cycles_during_l1_congestion']['sum'] for h in holders.values())
        paths[path] = {'independent_holders':count,'mean_hold_cycles':total/max(1,count),
                       'congested_slot_cycles':full,'congested_slot_share':full/max(1,full_slots)}
    return {'cycles':part['cycles'],'instructions':part['instructions'],
            'l1_full_cycles':part['mmu']['l1_mshr_full_cycles'],'holders_by_final_path':paths,
            'congestion_mix':d['congested_cycles_by_post_stlb_miss_holder_count'],
            'pim_stlb_request_phases':d['requests_by_origin_and_final_path']['pim']['stlb']}

def finish_case(job):
    name, folder, capture, old, proc, log, start = job
    log.close()
    require(proc.returncode == 0, f'{name} replay failed rc={proc.returncode}')
    payload = read(folder/'replay.json'); baseline = read(old/'replay.json')
    suite.legacy_equal(baseline, payload)
    validation = common.validate_replay(folder, read(capture/'conversion.json'), read(folder/'config.json'))
    validation['diagnostics'] = check_diagnostics(payload['summary'])
    validation['legacy_json_fields_exactly_equal'] = True
    validation['replay_sha256'] = common.digest(folder/'replay.json')
    write(folder/'validation.json', validation)
    result = summarize(payload['summary']['measurement'])
    result['wall_seconds'] = time.monotonic()-start
    write(folder/'results.json', result)
    write(folder/'state.json', {'status':'passed','finished_at':stamp(),'wall_seconds':result['wall_seconds']})
    print(f'{name}: passed; cycles={result["cycles"]}; path occupancy={result["holders_by_final_path"]}',flush=True)
    return result

def replays(names, binary, root, results):
    jobs = []
    try:
        for i, name in enumerate(names):
            jobs.append(launch_case(name, 4+i, binary, root))
        while jobs:
            guard(root)
            for job in list(jobs):
                name, folder, _, _, proc, _, start = job
                require(time.monotonic()-start < (36*3600 if name == 'deepseek' else 7200), name+' timeout')
                if proc.poll() is None:
                    continue
                results[name] = finish_case(job)
                jobs.remove(job)
                write(root/'partial-results.json', results)
            if jobs:
                time.sleep(10)
    except BaseException as error:
        for name, folder, _, _, proc, log, _ in jobs:
            stop(proc); log.close()
            write(folder/'state.json', {'status':'stopped_or_failed','reason':str(error),'at':stamp()})
        raise

def worker(root):
    try:
        guard(root)
        require(set(range(4,8)).issubset(os.sched_getaffinity(0)), 'CPUs 4-7 unavailable')
        write(root/'manifest.json', {'started_at':stamp(),'source':str(SOURCE),
              'source_sha256':{str(p.relative_to(SOURCE)):common.digest(p) for p in SOURCE.rglob('*')
                               if p.is_file() and '__pycache__' not in p.parts},
              'disk_budget_gib':12,'minimum_free_gib':120,'minimum_available_memory_gib':12,
              'scope':'baseline instrumentation across DeepSeek and four scientific loads; reuse all accepted traces',
              'formal_steady_state_claim':False,'strict_model_numeric_gate':False})
        write(root/'state.json', {'status':'running','phase':'build_and_validate','at':stamp()})
        binary = build(root)
        write(root/'state.json', {'status':'running','phase':'scientific_baselines','at':stamp()})
        results = {}; replays(LOADS,binary,root,results)
        write(root/'state.json', {'status':'running','phase':'deepseek_baseline','at':stamp()})
        replays(['deepseek'],binary,root,results)
        write(root/'results.json', {'status':'passed','finished_at':stamp(),'loads':results})
        write(root/'state.json', {'status':'passed','phase':'complete','at':stamp()})
    except BaseException as error:
        write(root/'state.json', {'status':'failed','error':str(error),'at':stamp()})
        raise

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--worker',action='store_true')
    args = parser.parse_args(); root = args.output.resolve()
    require(root.parent == BASE and root.name.startswith('stage518-rootcause-'), 'unexpected output path')
    if args.worker:
        worker(root)
    else:
        require(shutil.disk_usage(BASE).free >= 132*GIB, 'need 12 GiB budget plus 120 GiB reserve')
        root.mkdir(exist_ok=False)
        with (root/'launcher.log').open('x') as log:
            proc = subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--output',str(root),'--worker'],
                                    stdout=log,stderr=log,stdin=subprocess.DEVNULL,start_new_session=True)
        write(root/'launcher.json', {'pid':proc.pid,'started_at':stamp(),'source':str(SOURCE)})
        print(json.dumps({'status':'launched','pid':proc.pid,'output':str(root)}))
