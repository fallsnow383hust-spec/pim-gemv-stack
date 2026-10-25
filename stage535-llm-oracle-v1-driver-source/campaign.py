"""Bounded Stage534 LLM replay campaign. Existing input only; never recaptures."""
from pathlib import Path
import argparse, copy, gzip, hashlib, json, os, signal, subprocess, sys, time

sys.dont_write_bytecode = True
BASE = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
VALID = BASE / 'stage534-validation-r1'
SOURCE = VALID / 'stage534-split-pim-v1-source'
BINARY = VALID / 'release/pim_ooo'
BINARY_SHA = '0561d792a3e6f8ccec3917dd0bb4e2a0ce8b6690d650a1611d0fd71bbe38f565'
CASES = ['baseline', 'pim_l1', 'pim_stlb', 'pim_pwc', 'pte_l1d', 'pte_l2', 'pte_llc']
FLAGS = dict(PIM_HOST_ASYNC_TRACE='1', PIM_HOST_TYPED_TRACE='1', PIM_HOST_FAST_STATS='1')
GIB = 1024**3

def read(p): return json.loads(Path(p).read_text())
def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda: f.read(1024**2), b''): h.update(b)
    return h.hexdigest()
def save(p, v):
    p = Path(p); tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(v, indent=2, sort_keys=True, allow_nan=False) + '\n'); tmp.replace(p)
def require(ok, why):
    if not ok: raise RuntimeError(why)
def stamp(): return time.strftime('%Y-%m-%dT%H:%M:%S%z')
def metadata(p):
    s = Path(p).stat()
    return dict(bytes=s.st_size, mtime_ns=s.st_mtime_ns, device=s.st_dev, inode=s.st_ino)

def check_summary(s, contract, case):
    require(s['status'] == 'passed', 'simulator status')
    n, b = contract['total_instructions'], contract['measurement_begin_event_seq']
    require(s['instructions'] == s['retired'] == n, 'full retirement')
    require(s['decode_windows'] == contract['decode_windows'], 'decode windows')
    m = s['measurement']
    require(m['warmup_instructions'] == b and m['retired'] == m['instructions'] == n-b, 'ROI boundary')
    require(s['pim_issued'] == contract['pim_instructions'], 'PIM instruction count')
    for part in (s, m):
        require(part['translation_requests'] == part['translation_responses'], 'translation conservation')
        require(part['data_requests'] == part['data_responses'], 'data conservation')
        ac = part['translation_accounting']; owners = ac['by_owner']
        require(ac['retired_architectural_instructions'] == part['retired'], 'MPKI denominator')
        for v in owners.values():
            require(v['requests'] == v['completed'], 'owner completion')
            require(v['merged_walk_path'] <= v['walk_path'], 'merged walk count')
            for level in ('l1', 'stlb'):
                q = v[level]
                require(q['tag_hits'] + q['tag_misses'] == q['tag_lookups'], 'tag conservation')
                require(q['tag_lookups'] + q['oracle_bypasses'] == q['probes'], 'probe conservation')
        p = part.get('pim_instructions', part.get('translation_bottleneck', {}).get('pim_instructions'))
        require(owners['pim_matrix']['requests'] == p, 'one demanded matrix base per PIM')
        require(2*p <= sum(v['requests'] for k, v in owners.items() if k.startswith('pim')) <= 3*p,
                'matrix plus vector page-split contract')
        d = part['stage524']
        require(d['oracle_issued'] == d['oracle_completed'] == sum(d['return_levels_dram_l1d_l2_llc']), 'PTE oracle completion')
        if case.startswith('pte_'):
            target = {'pte_l1d': 1, 'pte_l2': 2, 'pte_llc': 3}[case]
            require(d['pte_reads_issued'] == d['pte_reads_completed'], 'PTE completion')
            require(d['cache_levels'][target-1]['forwarded_reads'] == 0, 'target forwarded oracle PTE')
            require(sum(d['return_levels_dram_l1d_l2_llc'][target+1:]) == 0, 'oracle below target')
        else: require(d['oracle_issued'] == 0, 'unexpected PTE oracle')
        if case in ('pim_l1', 'pim_stlb'):
            level = 'l1' if case == 'pim_l1' else 'stlb'
            require(all(v[level]['effective_misses'] == 0 for k, v in owners.items() if k.startswith('pim')),
                    'TLB oracle effective misses')
    backend = s['bounded_backend']; cfg = backend['config']
    for ctr, part in [(backend['counters'], s), (backend['measurement_counters'], m)]:
        p = part.get('pim_instructions', part.get('translation_bottleneck', {}).get('pim_instructions'))
        require(ctr['completed'] == p and ctr['returned_bytes'] == p*128, 'bounded result conservation')
        require(sum(ctr['group_completed']) == p and sum(ctr['lane_returned_bytes']) == p*128, 'routing conservation')
        require(ctr['merge_wait'] == ctr['accumulator_wait'] + ctr['merge_resource_wait'], 'merge accounting')
        require(all(x*cfg['compute_interval'] <= part['cycles'] + cfg['compute_interval'] for x in ctr['group_completed']), 'compute throughput upper bound')
        require(all(x/128*cfg['return_beat_cycles'] <= part['cycles'] + cfg['return_beat_cycles'] for x in ctr['lane_returned_bytes']), 'return bandwidth upper bound')

def metrics(s):
    m = s['measurement']; n = m['retired']; owners = m['translation_accounting']['by_owner']
    out = dict(cycles=m['cycles'], retired=n, ipc=n/m['cycles'], simulated_ms=m['cycles']/2e6,
               pim_instructions=m['pim_instructions'], layout_sha256=s['physical_layout']['layout_sha256'],
               cpu_requests=owners['cpu']['requests'], data_requests=m['data_requests'],
               full_ordering_footprint_ranges=m['stage522']['full_ordering_footprint_ranges'])
    for label, keys in [('cpu', ['cpu']), ('pim', ['pim_matrix', 'pim_vector', 'pim_other'])]:
        rows = [owners[k] for k in keys]; walks = sum(r['completed_walks'] for r in rows)
        v = dict(independent_walks=walks, ptw_pki=1000*walks/n,
                 mean_walk_cycles=sum(r['walk_cycles'] for r in rows)/walks if walks else None,
                 merged_waiters=sum(r['merged'] for r in rows), walk_path_requests=sum(r['walk_path'] for r in rows),
                 pte_transactions={level:sum(r['pte_transactions'][level] for r in rows) for level in rows[0]['pte_transactions']})
        for level in ('l1', 'stlb'):
            v[level+'_tag_miss_mpki'] = 1000*sum(r[level]['tag_misses'] for r in rows)/n
            v[level+'_effective_miss_mpki'] = 1000*sum(r[level]['effective_misses'] for r in rows)/n
        out[label] = v
    return out

def prepare(root):
    require(root.parent == BASE and root.name == 'stage535-llm-oracle-v1', 'new campaign path')
    require(not root.exists(), 'refuse overwrite or restart')
    sys.path.insert(0, str(VALID/'stage534-split-pim-v1-driver-source'))
    import linux_gate as guard
    before = guard.resources(BASE); guard.check(before)
    require(sha(BINARY) == BINARY_SHA, 'binary differs from verified Release')
    require(read(VALID/'logs-release-r2/verification.json')['status'] == 'passed', 'Release gate')
    require(read(VALID/'logs-asan-r1/verification.json')['status'] == 'passed', 'ASan gate')
    capture = BASE/'deepseek15-pilot-v2'; trace = capture/'mixed-v12.jsonl.gz'
    contract = read(capture/'conversion.json')
    require(contract['total_instructions'] == 78188062 and contract['pim_instructions'] == 3014784, 'unexpected pilot contract')
    with gzip.open(trace, 'rt') as f: header = json.loads(f.readline(1024*1024))
    require(header['pim_capture'] == 'native-instruction' and header['cpu_reference_instructions_suppressed'] == 0,
            'native instruction provenance')
    require(header['decode_windows'] == contract['decode_windows'] and header['measurement_begin_event_seq'] == contract['measurement_begin_event_seq'], 'header/contract mismatch')
    require(header['omitted_pim_support'] == [], 'missing CPU support')
    root.mkdir(); save(root/'resources-before.json', before)
    for name in ('conversion.json', 'capture-check.json', 'workload.json'):
        save(root/name, read(capture/name))
    (root/'mmu.cfg').write_bytes((SOURCE/'configs/stage510_decode_mmu.cfg').read_bytes())
    trace_meta = metadata(trace)
    recorded = dict((line.split(maxsplit=1)[1].strip(), line.split()[0]) for line in (capture/'trace.sha256').read_text().splitlines())
    manifest = dict(schema='stage535-llm-oracle-v1', prepared_at=stamp(), simulator_stage='Stage534 bounded_v2',
                    cases=CASES, layers=28, warmup_tokens=1, measured_tokens=1, role='short-window diagnostic and runtime pilot',
                    strict_model_numeric_gate='not established by this replay', steady_state_claim=False,
                    trace=str(trace), trace_metadata=trace_meta, historical_trace_sha256=recorded[str(trace)],
                    large_trace_rehashed=False, binary=str(BINARY), binary_sha256=BINARY_SHA,
                    mmu_sha256=sha(root/'mmu.cfg'), flags=FLAGS, concurrency=2,
                    limits=dict(disk_reserve_gib=125, mem_available_reserve_gib=16, cumulative_stage518_gib=15.75,
                                aggregate_replay_tree_rss_gib=12, per_process_address_space_gib=12,
                                process_swap_bytes=0, per_case_hours=12, campaign_hours=96, file_bytes=512*1024**2),
                    intervention_scope='PIM demand only; ordinary CPU requests unchanged directly; shared-state effects retained',
                    future_full28_w8_m8='requires new capture and separate approved storage budget')
    for case in CASES:
        folder=root/case; folder.mkdir()
        cfg=read(SOURCE/'configs/stage534-singlebase'/f'{case}.json')
        cfg['scope']='Full 28-layer DeepSeek-R1-Distill-Qwen-1.5B; 1 warmup + 1 measured decode; diagnostic only'
        cfg['simulation']=dict(max_cycles=10_000_000_000, summary_only=True)
        cfg['physical_layout']=dict(policy='champsim', seed=None,
                                   **{('manifest_out' if case == 'baseline' else 'manifest_in'):str(root/'layout.json')})
        require(cfg['translation_prefetch']['policy'] == 'none', 'prefetch outside requested matrix')
        save(folder/'config.json',cfg)
    save(root/'manifest.json',manifest)
    save(root/'driver-sha256.json',{p.name:sha(p) for p in Path(__file__).parent.glob('*.py')})
    save(root/'state.json',dict(status='prepared',at=stamp(),formal_full28_w8_m8_started=False))
    print(json.dumps(manifest),flush=True)

def run(root):
    import fcntl, resource
    sys.path.insert(0,str(VALID/'stage534-split-pim-v1-driver-source'))
    import linux_gate as guard
    require(root.parent == BASE and root.name == 'stage535-llm-oracle-v1', 'campaign path')
    manifest=read(root/'manifest.json'); contract=read(root/'conversion.json')
    require(read(root/'state.json')['status']=='prepared', 'refuse restart')
    require(sha(BINARY)==BINARY_SHA, 'binary changed')
    lock=(root/'campaign.lock').open('x'); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    trace=Path(manifest['trace']); active={}; done={}; pending=CASES.copy(); started=time.monotonic()
    slots=[]; seen=set()
    for cpu in (8,9):
        top=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        key=((top/'physical_package_id').read_text().strip(),(top/'core_id').read_text().strip())
        siblings=[]
        for part in (top/'thread_siblings_list').read_text().strip().split(','):
            a,_,b=part.partition('-'); siblings.extend(range(int(a),int(b or a)+1))
        require(key not in seen and set(siblings)<=os.sched_getaffinity(0),'physical core unavailable')
        seen.add(key);slots.append(siblings)
    save(root/'topology.json',slots)
    def limits():
        resource.setrlimit(resource.RLIMIT_AS,(12*GIB,12*GIB))
        resource.setrlimit(resource.RLIMIT_FSIZE,(512*1024**2,512*1024**2))
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    def event(name,**kw):
        row=dict(at=stamp(),event=name,**kw)
        with (root/'events.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
        print(json.dumps(row),flush=True)
    def stop(p):
        if p.poll() is None:
            require(os.getpgid(p.pid)==p.pid and os.getsid(p.pid)==p.pid,'owned process identity')
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
    def interrupted(*_):raise RuntimeError('campaign interrupted')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    def publish():
        if 'baseline' in done:
            base=done['baseline']
            for case,row in done.items():
                require(row['layout_sha256']==base['layout_sha256'] and row['retired']==base['retired'],'matched layout/ROI')
                require(all(row[k]==base[k] for k in ('pim_instructions','cpu_requests','data_requests','full_ordering_footprint_ranges')),
                        'architectural stream or input ordering count changed')
                row.update(speedup=base['cycles']/row['cycles'],cycle_reduction=1-row['cycles']/base['cycles'],
                           ipc_speedup=row['ipc']/base['ipc'])
                save(root/case/'results.json',row)
        save(root/'results.json',done)
    layout_ready=False; last_guard=-100; peak_rss=0; last_snapshot=-100
    try:
        while active or pending:
            elapsed=time.monotonic()-started
            require(elapsed<96*3600,'campaign timeout')
            require(not (root/'STOP').exists(),'STOP requested')
            require(metadata(trace)==manifest['trace_metadata'],'input metadata changed')
            if elapsed-last_guard>=5:
                resources=guard.resources(BASE);guard.check(resources)
                save(root/'resources-current.json',resources);last_guard=elapsed
            used=sum(guard.process_rss(a['proc'].pid)[0] for a in active.values())
            swapped=sum(guard.process_rss(a['proc'].pid)[1] for a in active.values())
            peak_rss=max(peak_rss,used)
            require(used<12*GIB and swapped==0,'aggregate process RAM/swap guard')
            for case,a in list(active.items()):
                require(time.monotonic()-a['start']<12*3600,case+' timeout')
                p=a['proc']
                if p.poll() is None:continue
                require(p.returncode==0,case+f' exited {p.returncode}; no automatic retry')
                s=read(root/case/'replay.json')['summary'];check_summary(s,contract,case)
                done[case]=metrics(s);done[case]['host_wall_seconds']=time.monotonic()-a['start']
                save(root/case/'validation.json',dict(status='passed',at=stamp(),accounting=True,
                    scope='same input diagnostic; no numeric certification or steady-state claim'))
                slots.append(a['cpus']);del active[case];publish()
                event('CASE_VALIDATED',case=case,cycles=done[case]['cycles'],host_wall_seconds=done[case]['host_wall_seconds'])
            # The first progress record is emitted after layout construction and fsync.
            log=root/'baseline/replay.log'
            if not layout_ready and log.exists() and 'STAGE511_PROGRESS' in log.read_text():
                layout=read(root/'layout.json');layout_ready=True
                save(root/'layout-identity.json',dict(layout_sha256=layout['layout_sha256'],file_sha256=sha(root/'layout.json'),bytes=(root/'layout.json').stat().st_size))
            while pending and slots and (pending[0]=='baseline' or layout_ready):
                case=pending.pop(0);cpus=slots.pop(0);folder=root/case
                cmd=['taskset','-c',','.join(map(str,cpus)),'/usr/bin/time','-v','-o',str(folder/'resources.txt'),
                     str(BINARY),str(folder/'config.json'),str(root/'mmu.cfg'),str(trace),str(folder/'replay.json')]
                with (folder/'replay.log').open('x') as f:
                    p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,
                        env={**os.environ,**FLAGS},start_new_session=True,preexec_fn=limits)
                active[case]=dict(proc=p,start=time.monotonic(),cpus=cpus)
                start_ticks=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()[19]
                save(folder/'process.json',dict(pid=p.pid,pgid=p.pid,sid=p.pid,start_ticks=start_ticks,at=stamp(),command=cmd,cpus=cpus))
                event('CASE_STARTED',case=case,pid=p.pid,cpus=cpus)
            if elapsed-last_snapshot>=5:
                save(root/'state.json',dict(status='running',at=stamp(),controller_pid=os.getpid(),
                    active=list(active),pending=pending,completed=list(done),elapsed_seconds=elapsed,
                    peak_aggregate_sampled_rss_bytes=peak_rss,formal_full28_w8_m8_started=False));last_snapshot=elapsed
            time.sleep(.5)
        publish();save(root/'state.json',dict(status='completed',at=stamp(),cases=7,
            elapsed_seconds=time.monotonic()-started,peak_aggregate_sampled_rss_bytes=peak_rss,
            formal_full28_w8_m8_started=False))
        event('CAMPAIGN_COMPLETED',cases=7)
    except BaseException as e:
        for a in active.values():stop(a['proc'])
        save(root/'state.json',dict(status='failed',at=stamp(),error=str(e),completed=list(done),pending=pending))
        event('CAMPAIGN_FAILED',error=str(e));raise

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','run']);p.add_argument('root',type=Path)
    a=p.parse_args();globals()[a.action](a.root.resolve())
