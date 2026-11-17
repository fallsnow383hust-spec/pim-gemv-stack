"""Run the four translation counterfactuals against the seven accepted warm1 windows."""
import fcntl
import os
from pathlib import Path
import shlex
import sys
import time
import traceback

from ram_workspace import (WORK, GIB, SERVER, HostMemoryReserveReached, available_memory,
                           check, enter, monitored, read, save, timestamp)
from strata_campaign import (ADMISSION_BYTES, BIN, CACHE, HASHES, HOST_RESERVE_BYTES, MMU,
                             PIPE, UNITS, inspect_case, reference_jobs, sha)

BASE = Path('/tmp/pim-four-compute-strata-20261116-v1')
SHARED = Path('/tmp/pim-four-oracle-shared-20261117')
PREFIX = 'pim-four-oracle-'
LANES = {'a': 'pim-l1', 'b': 'mshr-release', 'c': 'mshr-only', 'd': 'leaf-release'}
GATE = SERVER/'neighborhood-speedup-20261111-v1/gate.jsonl.gz'
ALLOCATOR = Path('/usr/lib/x86_64-linux-gnu/libjemalloc.so.2')
HOST_ENV = {'LD_PRELOAD': str(ALLOCATOR),
            'MALLOC_CONF': 'narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0'}
# Readers import the frozen normalizer and transport from the existing baseline job.
sys.path.append(str(BASE))


def schedule(lane):
    windows=[u+'-warm1' for u in UNITS]
    variant=LANES[lane]
    later=[window+'/'+variant for window in windows[1:]]
    if lane in ('a','b'):
        # Both first-window comparisons were already assigned to these original workers.
        second='mshr-only' if lane=='a' else 'leaf-release'
        return [windows[0]+'/'+variant, windows[0]+'/'+second, *later]
    return later


def capacities(variant):
    return (1088, 1088) if variant in ('mshr-only', 'mshr-release') else (8, 16)


def profiles(variant):
    pipeline = PIPE
    if variant == 'pim-l1':
        config = read(PIPE)
        config['pim'].update(pim_perfect_l1=True, tlb_oracle_normal_lookup=True)
        pipeline = WORK/'pim-l1.json'
        save(pipeline, config)
    l1, stlb = capacities(variant)
    fields = dict(line.split() for line in MMU.read_text().splitlines() if line.strip())
    fields.update(l1_mshrs=str(l1), stlb_mshrs=str(stlb))
    if variant in ('leaf-release', 'mshr-release'):
        fields['pwc_leaf_wait_release'] = '1'
    cfg = WORK/(variant+'.cfg')
    cfg.write_text(''.join(f'{k} {v}\n' for k, v in fields.items()))
    return pipeline, cfg


def inspect_variant(output, reference, variant):
    s = read(output)['summary']
    m, base = s['measurement'], reference['measurement']
    release = variant in ('leaf-release', 'mshr-release')
    large = variant in ('mshr-only', 'mshr-release')
    pim_hit = variant == 'pim-l1'
    l1, stlb = capacities(variant)
    check(s['status']=='passed' and s['mmu_resources']==dict(l1_mshrs=l1, stlb_mshrs=stlb,
          pending_queue=4, walkers=4, page_table_levels=4), 'MMU resources')
    check(s['bounded_backend']['config']==reference['bounded_backend']['config']
          and s['physical_layout']==reference['physical_layout'], 'PIM hardware or page mapping')
    check(s['instruction_translation']['itlb_mshrs']==4 and s['mmu_final_occupancy']==[0]*5
          and s['instruction_translation']['final_itlb_mshrs']==0, 'ITLB resources or drain')
    check(bool(s.get('pim_perfect_l1_counterfactual'))==pim_hit and not s.get('all_demand_l1_hit')
          and not s['ideal_translation_oracle'] and not s['perfect_l1_counterfactual'], 'Oracle scope')
    for key in ('warmup_instructions', 'retired', 'pim_instructions', 'translation_requests', 'data_requests'):
        check(m[key]==base[key], 'ROI population '+key)
    for w in (s,m):
        q, f = w['mmu'], w['instruction_translation']
        a = w['translation_accounting']['by_owner']
        check(w['translation_requests']==w['translation_responses'] and w['data_requests']==w['data_responses']
              and f['requests']==f['completed']==f['hits']+f['misses'] and f['requests']>0, 'unbalanced requests')
        check(not w['neighborhood']['enabled'] and w['prefetch']['issued']==0, 'extra mechanism')
        check(q['leaf_wait']['release_on_accept']==release and
              q['leaf_wait']['release_count']==q['leaf_wait']['release_completed'], 'leaf completion')
        if not release:
            check(q['leaf_wait']['release_count']==0, 'unexpected detached leaf')
        if large:
            check(q['l1_mshr_full_cycles']==q['stlb_mshr_full_cycles']==0, 'expanded resource still saturated')
        check(a['cpu']['l1']['oracle_resolved_misses']==a['cpu']['l1']['oracle_bypasses']==0 and
              a['cpu']['l1']['tag_lookups']==a['cpu']['l1']['probes'], 'CPU idealization')
        if pim_hit:
            for owner in ('pim_matrix','pim_vector','pim_other'):
                lookup=a[owner]['l1']
                check(lookup['effective_hits']==lookup['probes']==lookup['tag_lookups']==a[owner]['requests']
                      and lookup['oracle_bypasses']==a[owner]['stlb']['probes']==0, 'PIM L1 coverage')
    if release:
        check(s['mmu']['leaf_wait']['release_count']>0, 'no actual leaf release')
    if pim_hit:
        a=s['translation_accounting']['by_owner']
        check(a['pim_matrix']['l1']['oracle_resolved_misses']>0 and a['cpu']['l1']['effective_misses']>0,
              'PIM and CPU scope not exercised')
    cycles = m['cycles']
    return dict(cycles=cycles, baseline_cycles=base['cycles'], speedup=base['cycles']/cycles,
                cycle_reduction_pct=100*(base['cycles']-cycles)/base['cycles'],
                walks=m['mmu']['walks'], pte_lines=m['mmu']['memory_transactions'],
                releases=m['mmu']['leaf_wait']['release_count'], itlb=m['instruction_translation'],
                pim=m['pim_instructions'], digest=sha(output))


def pilot(cg, variants, configs):
    folder = WORK/'pilots'/str(time.time_ns())
    folder.mkdir(parents=True)
    env=dict(os.environ, PIM_HOST_ASYNC_TRACE='0', PIM_HOST_TYPED_TRACE='0')
    control=None
    receipt={}
    for name in ('native-control','allocator-control',*variants):
        pipe,cfg = configs.get(name,(PIPE,MMU))
        output=folder/(name+'.json')
        monitored([BIN,pipe,cfg,GATE,output],folder/(name+'.log'),cg,timeout=300,
                  env=env if name=='native-control' else {**env,**HOST_ENV},reserve_bytes=HOST_RESERVE_BYTES)
        s=read(output)['summary']
        check(s['status']=='passed' and s['measurement']['retired']==15872 and
              s['measurement']['warmup_instructions']==512, 'pilot ROI')
        if control is None:
            control=s
        elif name=='allocator-control':
            check(control==s, 'host allocator changed simulator statistics')
        else:
            inspect_variant(output,control,name)
        receipt[name]=dict(cycles=s['measurement']['cycles'],digest=sha(output),physical_layout=s['physical_layout']['layout_sha256'])
    save(WORK/'pilots.json',dict(time=timestamp(),input_sha256=sha(GATE),directory=str(folder.relative_to(WORK)),cases=receipt))


def heartbeat(log):
    if not log.is_file():
        return False
    with log.open('rb') as stream:
        return b'STAGE511_PROGRESS ' in stream.read(8192)


def same_process(activity):
    try:
        return process_start(activity['pid'])==activity['start_ticks']
    except (FileNotFoundError,ProcessLookupError):
        return False


def process_start(pid):
    return int(Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[19])


def admit(cg, peers, attempt, key):
    # Serialize reservations until the preceding simulator has actually finished constructing its layout.
    activity=dict(status='waiting',generation=2,pid=os.getpid(),start_ticks=process_start(os.getpid()),
                  priority=time.time_ns(),case=key,attempt=str(attempt.relative_to(WORK)))
    save(WORK/'activity.json',activity)
    with (SHARED/'admission-v2.lock').open('rb') as lock:
        while True:
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:
                mem=available_memory()
                busy=False
                for peer in peers:
                    path=peer/'activity.json'
                    if not path.is_file():
                        continue
                    other=read(path)
                    if other.get('status') not in ('starting','waiting') or not same_process(other):
                        continue
                    if other['status']=='starting':
                        busy |= not heartbeat(peer/other['attempt']/'sim.log')
                    elif other.get('generation')==2:
                        busy |= other['priority']<activity['priority']
                baseline_procs=cg.parent/(BASE.name+'.service')/'cgroup.procs'
                if baseline_procs.is_file() and baseline_procs.read_text().strip():
                    baseline=read(BASE/'state.json')
                    if baseline['status']=='waiting_memory':
                        busy=True
                    elif baseline['status']=='running':
                        busy |= not heartbeat(BASE/baseline['case']/'sim.log')
                if mem>=ADMISSION_BYTES and not busy:
                    save(WORK/'activity.json',dict(activity,status='starting',admission_available=mem))
                    return
            finally:
                fcntl.flock(lock,fcntl.LOCK_UN)
            save(WORK/'state.json',dict(status='waiting_admission',case=key,available=mem,
                                        required=ADMISSION_BYTES,peer_or_baseline_priority=busy,time=timestamp()))
            time.sleep(3)


def run(lane):
    unit=PREFIX+lane+'-20261117'
    check(WORK.name==unit,'lane identity')
    cg=enter(unit)
    check((cg/'memory.max').read_text().strip()==str(20*GIB) and len(os.sched_getaffinity(0))==1,'cgroup and core affinity')
    peers=[WORK.parent/(PREFIX+k+'-20261117') for k in LANES if k!=lane]
    for path,digest in HASHES.items():
        check(sha(path)==digest,'frozen baseline input or binary '+str(path))
    stat=CACHE.stat()
    check([stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]==[27,107287,595440594,1794382031339209629],
          'first-window cache identity')
    contract=read(BASE/'strata-contract.json')
    check(read(BASE/'input-ready.json')['sha256']==contract['raw']['sha256'],'input receipt')
    controls=read(BASE/'campaign.json')['accepted']
    windows=[u+'-warm1' for u in UNITS]
    for window in windows:
        check(sha(BASE/window/'output.json')==controls[window]['metrics']['output_sha256'],'paired control '+window)
    order=schedule(lane)
    variants=tuple(dict.fromkeys(key.split('/')[1] for key in order))
    configs={v:profiles(v) for v in variants}
    save(WORK/'state.json',dict(status='pilots',time=timestamp()))
    pilot(cg,variants,configs)
    jobs=reference_jobs()
    receipt=WORK/'oracle.json'
    data=read(receipt) if receipt.exists() else dict(start=timestamp(),accepted={},failed={},interruptions=[])
    data.update(order=order,status='running',lane=lane,cpu=sorted(os.sched_getaffinity(0)),binary=HASHES[BIN],
                config_sha256={v:[sha(p),sha(c)] for v,(p,c) in configs.items()},host_allocator=HOST_ENV,
                baseline_pipeline=HASHES[PIPE],baseline_mmu=HASHES[MMU],host_reserve_bytes=HOST_RESERVE_BYTES,
                admission_bytes=ADMISSION_BYTES)
    for key,case in data['accepted'].items():
        check(key in order,'completed case outside this assignment')
        check(sha(WORK/case['attempt']/'output.json')==case['metrics']['digest'],'accepted output changed')
    pending=[k for k in order if k not in data['accepted'] and k not in data['failed']]
    save(receipt,data)
    while pending:
        key=pending.pop(0)
        window,v=key.split('/')
        directory=WORK/'attempts'/window/v/str(time.time_ns())
        directory.mkdir(parents=True)
        relative=str(directory.relative_to(WORK))
        admit(cg,peers,directory,key)
        data.update(current=key,attempt=relative); save(receipt,data)
        job=jobs[window]; pipe,cfg=configs[v]
        env=dict(os.environ,PIM_HOST_INSTRUCTION_LIMIT=str(job['end']-job['warmup_begin']),
                 PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0')
        source=[sys.executable,'-B',str(WORK/'oracle_worker.py'),'feed',window,str(directory)]
        simulator=['env',*(k+'='+val for k,val in HOST_ENV.items()),str(BIN),str(pipe),str(cfg),'-',str(directory/'output.json')]
        try:
            runtime=monitored(['bash','-o','pipefail','-c',shlex.join(source)+' | '+shlex.join(simulator)],
                directory/'sim.log',cg,env=env,state=WORK/'state.json',label=key,timeout=6*3600,reserve_bytes=HOST_RESERVE_BYTES)
            check(read(directory/'input.json')==controls[window]['input'],'submitted trace differs from baseline')
            ref=read(BASE/window/'output.json')['summary']
            l1,stlb=capacities(v)
            inspect_case(directory,job,ref['physical_layout']['layout_sha256'],l1_mshrs=l1,stlb_mshrs=stlb)
            metrics=inspect_variant(directory/'output.json',ref,v)
            data['accepted'][key]=dict(attempt=relative,metrics=metrics,runtime=runtime,
                                       baseline_digest=controls[window]['metrics']['output_sha256'])
        except HostMemoryReserveReached as exc:
            data['interruptions'].append(dict(case=key,attempt=relative,available=exc.available,
                                              reserve=exc.reserve_bytes,time=timestamp()))
            pending.append(key)
        except Exception:
            error=dict(case=key,attempt=relative,time=timestamp(),traceback=traceback.format_exc())
            save(directory/'failure.json',error)
            data['failed'][key]=error
        finally:
            save(WORK/'activity.json',dict(status='idle',time=timestamp()))
            save(receipt,data)
    data.update(current=None,status='completed_with_failures' if data['failed'] else 'completed',end=timestamp())
    save(receipt,data)
    save(WORK/'state.json',dict(status=data['status'],accepted=len(data['accepted']),failed=len(data['failed']),time=timestamp()))


if __name__=='__main__':
    if sys.argv[1:2]==['feed']:
        from strata_feed import feed
        target=Path(sys.argv[3]).resolve()
        scope=target.relative_to(WORK/'attempts').parts
        lane=next(k for k in LANES if WORK.name==PREFIX+k+'-20261117')
        check(len(scope)==3 and scope[0]==sys.argv[2] and '/'.join(scope[:2]) in schedule(lane),
              'unassigned Oracle window')
        feed(sys.argv[2],source_dir=BASE,evidence_dir=target)
    else:
        try:
            run(sys.argv[1])
        except Exception:
            save(WORK/'failure.json',dict(time=timestamp(),traceback=traceback.format_exc()))
            save(WORK/'state.json',dict(status='failed',time=timestamp()))
            raise
