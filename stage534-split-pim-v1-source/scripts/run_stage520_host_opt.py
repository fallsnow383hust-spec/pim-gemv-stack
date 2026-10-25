#!/usr/bin/env python3
"""Independent, bounded host-optimization validation. Never overwrite Stage 5.18."""
from __future__ import annotations
import concurrent.futures
import gzip
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time

import run_stage518_rootcause as diagnostic

BASE = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
SOURCE = Path(__file__).resolve().parents[1]
ROOT = BASE/'stage520-host-opt-v2'
PRIOR = BASE/'stage520-host-opt-v1'
OLD = BASE/'stage518-rootcause-v1'
ORIGINAL = OLD/'validation/native-release/pim_ooo'
MMU = BASE/'stage513-fastmap-source-v1/configs/stage510_decode_mmu.cfg'
DEPS = '/home/xfy/projects/ChampSim/vcpkg_installed/x64-linux'
GIB = 1024**3
LOCK = threading.Lock()
CANCEL = threading.Event()
PROCESSES = set()
START = time.monotonic()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True)+'\n')
    tmp.replace(path)


def sha(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            result.update(block)
    return result.hexdigest()


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def guard():
    with LOCK:
        free = shutil.disk_usage(ROOT).free
        roots = [ROOT, SOURCE, BASE/'stage519-host-profile-v1', BASE/'stage519-host-profile-v1-source',
                 OLD, BASE/'stage518-rootcause-v1-source', BASE/'stage518-mshr-sensitivity-v1',
                 BASE/'stage518-mshr-sensitivity-v1-source',
                 PRIOR, BASE/'stage520-host-opt-v1-source']
        total = sum(p.stat().st_size for root in roots for p in root.rglob('*') if p.is_file())
        available = next(int(s.split()[1])*1024 for s in Path('/proc/meminfo').read_text().splitlines()
                         if s.startswith('MemAvailable:'))
        state = dict(at=stamp(), free_gib=free/GIB, combined_new_gib=total/GIB,
                     available_memory_gib=available/GIB)
        write(ROOT/'resources-current.json', state)
    if free < 120*GIB or total >= 12*GIB or available < 12*GIB:
        raise RuntimeError('resource limit: '+str(state))
    if CANCEL.is_set() or time.monotonic()-START > 5400:
        raise RuntimeError('controller cancelled or 90-minute wall limit reached')


def limits():
    resource.setrlimit(resource.RLIMIT_AS, (16*GIB,16*GIB))
    resource.setrlimit(resource.RLIMIT_FSIZE, (512*1024**2,512*1024**2))
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))


def stop(proc):
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def run(command, folder, name, env=None, cap=900, memory_cap=True):
    guard()
    started = time.monotonic()
    with (folder/(name+'.log')).open('x') as log:
        proc = subprocess.Popen([str(x) for x in command], stdout=log, stderr=log,
            stdin=subprocess.DEVNULL, start_new_session=True,
            env=dict(os.environ, **(env or {})), preexec_fn=limits if memory_cap else None)
        with LOCK:
            PROCESSES.add(proc)
        write(folder/(name+'.process.json'), dict(pid=proc.pid, command=list(map(str,command)),
              environment_overrides=env or {}, started_at=stamp(), wall_cap_seconds=cap))
        try:
            while proc.poll() is None:
                if time.monotonic()-started > cap:
                    raise TimeoutError(name+' wall cap exceeded')
                guard()
                time.sleep(2)
            wall = time.monotonic()-started
            if proc.returncode:
                raise RuntimeError(name+' failed with exit '+str(proc.returncode))
            return wall
        finally:
            stop(proc)
            with LOCK:
                PROCESSES.discard(proc)


def protect():
    paths = [p for p in (BASE/'stage518-rootcause-v1-source').rglob('*') if p.is_file()]
    paths += [p for p in (OLD/'validation/champsim').rglob('*') if p.is_file()]
    paths += [ORIGINAL, MMU, OLD/'results.json', OLD/'state.json']
    for load in ('deepseek','atax-2048x3072','bicg-2048x3072','gesummv-2048','gesummv-4096'):
        paths += [OLD/load/name for name in ('config.json','replay.json','results.json','validation.json')]
    return {str(path):sha(path) for path in paths}


def build():
    folder = ROOT/'validation'
    folder.mkdir()
    shutil.copytree(OLD/'validation/champsim', folder/'champsim')
    # The old MMU and actual core are copied without any edits.
    dest = folder/'native-release'
    run(['cmake','-S',SOURCE/'native/champsim_stage3','-B',dest,'-DCMAKE_BUILD_TYPE=Release',
         '-DCHAMPSIM_ROOT='+str(folder/'champsim'),'-DCHAMPSIM_DEPS='+DEPS],folder,'configure')
    run(['cmake','--build',dest,'-j','4'],folder,'build',cap=1200)
    run(['ctest','--test-dir',dest,'--output-on-failure'],folder,'contracts')
    run(['g++','-std=c++17','-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
         '-pthread',SOURCE/'native/champsim_stage3/host_async_tests.cc','-o',folder/'host-async-sanitized'],
         folder,'sanitizer-build')
    run([folder/'host-async-sanitized'],folder,'sanitizer-tests',memory_cap=False)
    binary = dest/'pim_ooo'
    run([sys.executable,SOURCE/'scripts/run_stage511_suite.py','probe','--old-binary',ORIGINAL,
         '--binary',binary,'--profile',SOURCE/'configs/stage510_decode_baseline.json',
         '--mmu',MMU,'--output',folder/'policy-equality'],folder,'policy-equality')
    for new in (folder/'policy-equality').glob('*.new.json'):
        old = new.with_name(new.name.replace('.new.json','.old.json'))
        if read(new) != read(old):
            raise RuntimeError('policy full JSON mismatch: '+new.name)
    write(folder/'validation.json',dict(status='passed',binary_sha256=sha(binary),
         mmu_unchanged=True,core_unchanged=True,host_queue_contracts=True,sanitizers=True,
         policy_equality=read(folder/'policy-equality/validation.json')))
    print('BUILD_AND_CONTRACTS_PASSED',flush=True)
    return binary


def prefixes():
    folder = ROOT/'deepseek-diagnostics'
    folder.mkdir()
    trace = Path(read(OLD/'deepseek/process.json')['command'][-2])
    started = time.monotonic()
    outputs = []
    with gzip.open(trace,'rt') as source:
        header = json.loads(source.readline())
        mapping = source.readline()
        for label,count,warm in [('audit',10000,2500),('prefix',2000000,250000)]:
            edited = dict(header, measurement_begin_event_seq=warm,
                decode_windows=[dict(decode_index=-1,phase='diagnostic_partial_decode',
                                    begin_event_seq=0,end_event_seq=count)],
                diagnostic_only=True, original_measurement_begin_event_seq=header['measurement_begin_event_seq'])
            path = folder/(label+'.jsonl.gz')
            stream = gzip.open(path,'xt',compresslevel=1)
            stream.write(json.dumps(edited)+'\n'); stream.write(mapping)
            outputs.append((stream,count))
        try:
            for index in range(2000000):
                line = source.readline()
                if not line:
                    raise RuntimeError('unexpected end of source prefix')
                for stream,count in outputs:
                    if index < count:
                        stream.write(line)
                if index % 100000 == 0:
                    guard()
                    if time.monotonic()-started > 600:
                        raise TimeoutError('prefix extraction timeout')
        finally:
            for stream,_ in outputs:
                stream.close()
    for label in ('audit','prefix'):
        config=read(OLD/'deepseek/config.json')
        config['simulation']['summary_only'] = label != 'audit'
        config['scope']='diagnostic fixed prefix only; not an 8+32 token performance result'
        write(folder/(label+'-config.json'),config)
    write(folder/'manifest.json',dict(source_trace=str(trace),source_size=trace.stat().st_size,
         source_mtime_ns=trace.stat().st_mtime_ns,diagnostic_only=True,
         purpose='old/new same-input regression; artificial diagnostic warmup boundary, not original measurement',
         prefix_events=2000000,audit_events=10000,
         hashes={name:sha(folder/name) for name in ('audit.jsonl.gz','prefix.jsonl.gz')}))
    print('BOUNDED_DEEPSEEK_PREFIXES_READY',flush=True)
    return folder


def replay(binary, config, trace, folder, name, flags=('1','1'), cpus='4,5', reference=None):
    result = folder/(name+'.json')
    resource_file = folder/(name+'.resources.txt')
    elapsed = run(['/usr/bin/time','-v','-o',resource_file,'taskset','-c',cpus,
        binary,config,MMU,trace,result],folder,name,
        env={'PIM_HOST_ASYNC_TRACE':flags[0],'PIM_HOST_FAST_STATS':flags[1],
             'PIM_HOST_TYPED_TRACE':'1'},cap=1200)
    payload = read(result)
    if reference is not None and payload != read(reference):
        write(folder/(name+'.validation.json'),dict(status='failed',reason='full JSON mismatch',reference=str(reference)))
        raise RuntimeError(name+' full JSON differs from reference')
    checks=diagnostic.check_diagnostics(payload['summary'])
    # GNU time measures the child, avoiding the controller's two-second polls.
    elapsed_line=next(s for s in resource_file.read_text().splitlines() if 'Elapsed (wall clock)' in s)
    fields=elapsed_line.rsplit(': ',1)[1].strip().split(':')
    precise_elapsed=sum(float(value)*60**power for power,value in enumerate(reversed(fields)))
    item=dict(name=name,wall_seconds=precise_elapsed,controller_wall_seconds=elapsed,
              cycles=payload['summary']['measurement']['cycles'],
              all_json_fields_equal=reference is not None,reference=str(reference),
              result_sha256=sha(result),diagnostics=checks,flags=flags)
    write(folder/(name+'.validation.json'),dict(status='passed',**item))
    print('CASE_PASSED '+json.dumps({k:v for k,v in item.items() if k in ('name','wall_seconds','cycles')}),flush=True)
    return item


def benchmark(binary, config, trace, folder, ablations=False, selected_flags=('1','1')):
    folder.mkdir()
    results=[]
    results.append(replay(ORIGINAL,config,trace,folder,'old-1'))
    reference=folder/'old-1.json'
    variants=[('selected-1',selected_flags)]
    if ablations:
        variants += [('stats-only-1',('0','1')),('typed-only',('1','0'))]
    variants += [('selected-2',selected_flags)]
    if ablations:
        variants += [('stats-only-2',('0','1'))]
    for name,flags in variants:
        results.append(replay(binary,config,trace,folder,name,flags,reference=reference))
    results.append(replay(ORIGINAL,config,trace,folder,'old-2',reference=reference))
    old=[r['wall_seconds'] for r in results if r['name'].startswith('old-')]
    new=[r['wall_seconds'] for r in results if r['name'].startswith('selected-')]
    report=dict(cases=results,old_median_seconds=statistics.median(old),
                new_median_seconds=statistics.median(new),host_speedup=statistics.median(old)/statistics.median(new),
                old_range_seconds=[min(old),max(old)],new_range_seconds=[min(new),max(new)],
                caution='Two runs per version, no confidence interval; fixed CPU affinity 4,5.')
    write(folder/'benchmark.json',report)
    return report


def science(binary,name,cpus,flags):
    folder=ROOT/'science'/name
    folder.mkdir()
    command=read(OLD/name/'process.json')['command']
    result=replay(binary,OLD/name/'config.json',command[-2],folder,'optimized',flags=flags,cpus=cpus,
                  reference=OLD/name/'replay.json')
    # Also preserve legacy acceptance's phase and instruction counts exactly via JSON equality.
    write(folder/'state.json',dict(status='passed',at=stamp()))
    return name,result


def main():
    ROOT.mkdir(exist_ok=False)
    write(ROOT/'state.json',dict(status='running',phase='waiting_for_v1_to_avoid_benchmark_contention',at=stamp(),pid=os.getpid()))
    before=protect()
    write(ROOT/'protected-before.json',before)
    write(ROOT/'manifest.json',dict(started_at=stamp(),source=str(SOURCE),original_binary=str(ORIGINAL),
        original_sha256=sha(ORIGINAL),wall_cap_seconds=5400,full_deepseek_run=False,
        disk_min_free_gib=120,combined_new_data_cap_gib=12,
        source_hashes={str(p.relative_to(SOURCE)):sha(p) for p in SOURCE.rglob('*')
                       if p.is_file() and '__pycache__' not in p.parts}))
    try:
        while read(PRIOR/'state.json')['status'] == 'running':
            guard()
            time.sleep(10)
        if read(PRIOR/'state.json')['status'] != 'bounded_validation_passed':
            raise RuntimeError('v1 did not finish successfully; preserve evidence and inspect before v2')
        write(ROOT/'state.json',dict(status='running',phase='build',at=stamp()))
        binary=build()
        write(ROOT/'state.json',dict(status='running',phase='deepseek_prefix_validation_and_benchmark',at=stamp()))
        # Read-only reuse of the already verified bounded inputs. No new trace copy.
        prefix=PRIOR/'deepseek-diagnostics'
        for name,digest in read(prefix/'manifest.json')['hashes'].items():
            if sha(prefix/name) != digest:
                raise RuntimeError('diagnostic input hash mismatch: '+name)
        audit=ROOT/'event-audit'; audit.mkdir()
        replay(ORIGINAL,prefix/'audit-config.json',prefix/'audit.jsonl.gz',audit,'old')
        replay(binary,prefix/'audit-config.json',prefix/'audit.jsonl.gz',audit,'new',reference=audit/'old.json')
        replay(binary,prefix/'audit-config.json',prefix/'audit.jsonl.gz',audit,'sync',flags=('0','1'),reference=audit/'old.json')
        deep=benchmark(binary,prefix/'prefix-config.json',prefix/'prefix.jsonl.gz',ROOT/'deepseek-prefix-benchmark',True)
        sync_median=statistics.median(r['wall_seconds'] for r in deep['cases'] if r['name'].startswith('stats-only-'))
        selected_flags=('1','1') if deep['new_median_seconds'] < sync_median else ('0','1')
        selection=dict(flags=selected_flags,typed_median_seconds=deep['new_median_seconds'],
                       sync_stats_median_seconds=sync_median,
                       note='Selected by this bounded prefix only; full scientific validation and separate ATAX timing follow.')
        write(ROOT/'selection.json',selection)
        write(ROOT/'partial-results.json',dict(deepseek_prefix_benchmark=deep))
        write(ROOT/'state.json',dict(status='running',phase='science_full_equality',at=stamp()))
        (ROOT/'science').mkdir()
        loads={}
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for pair in [('atax-2048x3072','bicg-2048x3072'),('gesummv-2048','gesummv-4096')]:
                futures=[pool.submit(science,binary,name,cpus,selected_flags) for name,cpus in zip(pair,('4,5','6,7'))]
                for future in concurrent.futures.as_completed(futures):
                    name,result=future.result(); loads[name]=result
                    write(ROOT/'partial-results.json',dict(deepseek_prefix_benchmark=deep,science=loads))
        write(ROOT/'state.json',dict(status='running',phase='atax_sequential_benchmark',at=stamp()))
        atax=read(OLD/'atax-2048x3072/process.json')['command']
        comparison=benchmark(binary,OLD/'atax-2048x3072/config.json',atax[-2],ROOT/'atax-benchmark',selected_flags=selected_flags)
        after=protect()
        if before != after:
            raise RuntimeError('original protected files changed')
        write(ROOT/'preservation-verification.json',dict(passed=True,files=len(before),original_binary_unchanged=True))
        write(ROOT/'results.json',dict(status='bounded_validation_passed',deepseek_prefix_benchmark=deep,
              science=loads,atax_benchmark=comparison,selection=selection,full_deepseek_equality_verified=False,
              original_preserved=True,finished_at=stamp()))
        write(ROOT/'state.json',dict(status='bounded_validation_passed',phase='complete',at=stamp()))
        guard()
    except BaseException as error:
        CANCEL.set()
        with LOCK:
            active=list(PROCESSES)
        for proc in active:
            stop(proc)
        write(ROOT/'state.json',dict(status='failed',error=repr(error),at=stamp()))
        raise


if __name__ == '__main__':
    main()
