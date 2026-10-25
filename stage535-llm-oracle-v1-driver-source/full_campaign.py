"""Approved full 28-layer 8+8 capture, conversion, and matched Oracle campaign."""
import fcntl, gzip, hashlib, json, os, resource, signal, subprocess, sys, time
from pathlib import Path
sys.dont_write_bytecode=True
from campaign import BASE, VALID, SOURCE, BINARY, BINARY_SHA, CASES, FLAGS, GIB
from campaign import read, save, sha, require, stamp, metadata, check_summary, metrics
sys.path.insert(0,str(VALID/'stage534-split-pim-v1-driver-source'))
import linux_gate as guards

ROOT=BASE/'stage535-full28-w8-m8-v1'
PILOT=BASE/'stage535-llm-oracle-v1'
DRIVER=Path(__file__).resolve().parent
MODEL=BASE/'deepseek15-model/DeepSeek-R1-Distill-Qwen-1.5B-BF16.gguf'
PROMPT=BASE/'stage513-source-v1/integrations/llama_cpp/stage513/prompt.txt'
REFERENCE=BASE/'stage513-build-v1/stage513-reference'
CAPTURE=BASE/'stage513-build-v1/llama-build/stage513-decode'
PIN=Path('/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin')
TOOL=BASE/'stage513-source-v1/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so'
ACTIVE={};PEAK=0;LAST_DISK=0;RESOURCES={};PHASE='preparing';BEGAN=0

def event(kind,**kw):
    row=dict(at=stamp(),event=kind,**kw)
    with (ROOT/'events.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
    print(json.dumps(row),flush=True)

def tree_bytes(path):
    return sum((Path(d)/f).stat().st_size for d,dirs,files in os.walk(path,followlinks=False) for f in files
               if not (Path(d)/f).is_symlink() and (Path(d)/f).is_file())

def guard(force=False):
    global PEAK,LAST_DISK,RESOURCES
    require(not (ROOT/'STOP').exists(),'STOP requested')
    require(time.monotonic()-BEGAN < 96*3600,'campaign 96h deadline')
    if force or time.monotonic()-LAST_DISK>=5:
        RESOURCES=guards.resources(BASE);new_bytes=tree_bytes(ROOT)
        require(RESOURCES['disk_free']>=115*GIB,'115 GiB disk reserve')
        require(RESOURCES['mem_available']>=16*GIB,'16 GiB MemAvailable reserve')
        require(RESOURCES['stage_storage']<55*GIB,'55 GiB cumulative storage cap')
        require(new_bytes+tree_bytes(PILOT)<40*GIB,'40 GiB new experiment storage cap')
        RESOURCES['this_task_bytes']=new_bytes+tree_bytes(PILOT)
        save(ROOT/'resources-current.json',RESOURCES);LAST_DISK=time.monotonic()
    usage=[guards.process_rss(a['proc'].pid) for a in ACTIVE.values()]
    rss=sum(x[0] for x in usage);swap=sum(x[1] for x in usage);PEAK=max(PEAK,rss)
    require(rss<12*GIB and swap==0,'aggregate process RSS/swap guard')
    for name,a in ACTIVE.items():require(time.monotonic()-a['start']<a['timeout'],name+' timeout')
    save(ROOT/'state.json',dict(status='running',phase=PHASE,at=stamp(),controller_pid=os.getpid(),
        active=list(ACTIVE),elapsed_seconds=time.monotonic()-BEGAN,peak_sampled_process_tree_rss_bytes=PEAK))

def limits(as_gib,file_gib):
    def apply():
        if as_gib is not None:resource.setrlimit(resource.RLIMIT_AS,(int(as_gib*GIB),)*2)
        resource.setrlimit(resource.RLIMIT_FSIZE,(int(file_gib*GIB),)*2)
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    return apply

def start(name,cmd,folder,timeout,as_gib=12,file_gib=.5,env=None,stdout_path=None):
    guard(force=True);folder.mkdir(exist_ok=True)
    log=folder/(name+'.log');out=stdout_path or log
    with Path(out).open('xb') as f:
        if stdout_path:
            with log.open('xb') as err:
                p=subprocess.Popen([str(x) for x in cmd],stdin=subprocess.DEVNULL,stdout=f,stderr=err,
                    start_new_session=True,env=env,preexec_fn=limits(as_gib,file_gib))
        else:
            p=subprocess.Popen([str(x) for x in cmd],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,
                start_new_session=True,env=env,preexec_fn=limits(as_gib,file_gib))
    ACTIVE[name]=dict(proc=p,start=time.monotonic(),timeout=timeout)
    ticks=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()[19]
    save(folder/(name+'.process.json'),dict(at=stamp(),pid=p.pid,pgid=p.pid,sid=p.pid,start_ticks=ticks,command=[str(x) for x in cmd]))
    event('PROCESS_STARTED',name=name,pid=p.pid)
    return p

def finish(name):
    a=ACTIVE[name];p=a['proc'];require(p.poll() is not None,'process still running')
    require(p.returncode==0,name+f' exited {p.returncode}; no retry')
    elapsed=time.monotonic()-a['start'];del ACTIVE[name]
    event('PROCESS_COMPLETED',name=name,wall_seconds=elapsed)
    return elapsed

def checked(name,cmd,folder,timeout,**kwargs):
    p=start(name,cmd,folder,timeout,**kwargs)
    while p.poll() is None:guard();time.sleep(.5)
    return finish(name)

def stop_all():
    for a in ACTIVE.values():
        p=a['proc']
        if p.poll() is None:
            require(os.getpgid(p.pid)==p.pid and os.getsid(p.pid)==p.pid,'ownership before termination')
            os.killpg(p.pid,signal.SIGTERM)
    for a in ACTIVE.values():
        p=a['proc']
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)

def prepare():
    require(not ROOT.exists(),'refuse existing full campaign')
    require(sha(BINARY)==BINARY_SHA,'verified simulator changed')
    prior=BASE/'deepseek15-long-w8-m32-v1'
    hashes=dict((line.split(maxsplit=1)[1].strip(),line.split()[0]) for line in (prior/'inputs.sha256').read_text().splitlines())
    verified={}
    for p in (REFERENCE,CAPTURE,TOOL,PROMPT):
        digest=sha(p);require(digest==hashes[str(p)],'capture input differs from original: '+p.name)
        verified[str(p)]=digest
    require(PIN.is_file() and MODEL.is_file(),'capture tool or existing model absent')
    teacher=[int(x) for x in (prior/'teacher.ids').read_text().split()][:16]
    old_work=read(prior/'workload.json')
    require(len(teacher)==16 and teacher==old_work['decode_input_token_ids'][:16],'teacher prefix')
    r=guards.resources(BASE)
    require(r['disk_free']>=155*GIB and r['mem_available']>=20*GIB and r['stage_storage']<15.75*GIB,
            'prelaunch admission budget changed; review before generating 40 GiB')
    ROOT.mkdir();(ROOT/'capture').mkdir();(ROOT/'capture/reference').mkdir()
    (ROOT/'capture/teacher.ids').write_text('\n'.join(map(str,teacher))+'\n')
    manifest=dict(schema='stage535-full28-w8-m8-v1',at=stamp(),authorization='User explicitly approved 40 GiB new files, 115 GiB disk reserve and 55 GiB cumulative budget on 2026-10-25.',
        cases=CASES,layers=28,warmup=8,measured=8,context=256,threads=1,weights='BF16',kv='F32',
        model_metadata=metadata(MODEL),historical_model_sha256=hashes[str(MODEL)],model_rehashed=False,
        input_sha256=verified,pin_sha256=sha(PIN),binary_sha256=BINARY_SHA,
        new_storage_cap_gib=40,native_file_cap_gib=12,mixed_file_cap_gib=26,cumulative_storage_cap_gib=55,
        disk_reserve_gib=115,mem_reserve_gib=16,aggregate_tree_rss_gib=12,process_swap_bytes=0,
        gzip_level=6,max_replay_concurrency=2,resources_before=r,
        capture_timeout_seconds=3*3600,conversion_timeout_seconds=6*3600,replay_timeout_seconds=12*3600,
        full_campaign_timeout_seconds=96*3600,capture_after_pilot=True,
        numerical_scope='Fixed teacher inputs and shape/retirement validation; no strict model-quality equivalence claim')
    save(ROOT/'manifest.json',manifest)
    save(ROOT/'driver-sha256.json',{p.name:sha(p) for p in DRIVER.glob('*.py')})
    save(ROOT/'state.json',dict(status='prepared',phase='waiting_for_pilot',at=stamp()))
    print(json.dumps(dict(status='prepared',path=str(ROOT),manifest=manifest)),flush=True)

def wait_pilot():
    global PHASE
    PHASE='waiting_for_pilot'
    launch=read(PILOT/'launch.json')
    while True:
        state=read(PILOT/'state.json')
        if state['status']=='completed':
            require(state['cases']==7,'pilot cases incomplete');break
        require(state['status'] in ('prepared','running'),'pilot failed; full task stops without recapture')
        proc=Path(f"/proc/{launch['pid']}")
        require(proc.exists(),'pilot controller no longer exists')
        require(proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]==launch['start_ticks'],'stale pilot PID')
        require('campaign.py' in proc.joinpath('cmdline').read_text(),'pilot command identity')
        guard();time.sleep(5)
    require(len(read(PILOT/'results.json'))==7,'pilot output count')
    guard(force=True);event('PILOT_PREREQUISITE_PASSED')

def capture_convert():
    global PHASE
    cap=ROOT/'capture';manifest=read(ROOT/'manifest.json')
    require(metadata(MODEL)==manifest['model_metadata'],'model metadata changed')
    for path,digest in manifest['input_sha256'].items():require(sha(path)==digest,'capture source changed')
    require(sha(PIN)==manifest['pin_sha256'],'Pin changed')
    args=['--model',MODEL,'--prompt-file',PROMPT,'--warmup','8','--measured','8','--kv-cache-f32',
          '--teacher-forcing-file',cap/'teacher.ids']
    env={k:v for k,v in os.environ.items() if k not in ('PIM_TRACE_DECODE_INDEX','PIM_STAGE512_VERIFY_GEMV','PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT')}
    env.update(PIM_TRACE_DRIVER_ROI='1',PIM_STAGE512_NATIVE_GEMV='0')
    require({2,3}.issubset(os.sched_getaffinity(0)),'capture CPUs unavailable')
    PHASE='reference'
    checked('reference',['taskset','-c','2','/usr/bin/time','-v','-o',cap/'reference/resources.txt',REFERENCE,*args,
        '--output',cap/'reference/workload.json','--routing-output',cap/'reference/routing.json'],cap/'reference',1800,env=env)
    ref=read(cap/'reference/workload.json')
    require(ref['passed'] and ref['completed_decode_tokens']==16 and ref['warmup_decode_tokens']==8 and ref['measured_decode_tokens']==8,'reference window')
    require(ref['decode_input_token_ids']==[int(x) for x in (cap/'teacher.ids').read_text().split()],'teacher tokens changed')
    require(ref['context_capacity']==256 and ref['threads']==1 and ref['kv_cache_type']=='f32','workload configuration')
    PHASE='capture';fifo=cap/'native.fifo';os.mkfifo(fifo)
    compressor=start('gzip-native',['taskset','-c','3','bash','-c','exec gzip -6 -n < "$1"','stage535',fifo],cap,3*3600,
                     as_gib=1,file_gib=12,stdout_path=cap/'native.jsonl.gz')
    env['PIM_STAGE512_NATIVE_GEMV']='1'
    checked('capture',['taskset','-c','2','/usr/bin/time','-v','-o',cap/'capture-resource.txt',PIN,'-t',TOOL,
        '-native_boundaries','1','-t','2000000000','-o',fifo,'-marker_output',cap/'markers.jsonl','--',CAPTURE,*args,
        '--traced','--output',cap/'workload.json','--routing-output',cap/'routing.json'],cap,3*3600,env=env,as_gib=None)
    while compressor.poll() is None:guard();time.sleep(.5)
    finish('gzip-native');require(fifo.is_fifo(),'unexpected FIFO replacement');fifo.unlink()
    PHASE='capture_validation'
    checked('gzip-native-check',['gzip','--test',cap/'native.jsonl.gz'],cap,3600)
    checked('capture-check',['python3','-B',BASE/'stage513-source-v1/scripts/check_stage513_capture.py',cap],cap,300)
    check=read(cap/'capture-check.json')
    require(check['decode_windows']==16 and check['pim_invocations']==197*16 and check['pim_instructions']==1507392*16,
            'full28 GEMV/PIM shape counts differ')
    PHASE='conversion'
    checked('conversion',['taskset','-c','2','/usr/bin/time','-v','-o',cap/'conversion-resource.txt',
        'python3','-B',DRIVER/'convert_full.py',cap],cap,6*3600,file_gib=26,stdout_path=cap/'conversion.json')
    PHASE='conversion_validation'
    checked('gzip-mixed-check',['gzip','--test',cap/'mixed-v12.jsonl.gz'],cap,3600)
    conv=read(cap/'conversion.json');work=read(cap/'workload.json')
    require(conv['native_pim_validation']['status']=='passed','native producer/operand validation')
    require(conv['total_instructions']==conv['cpu_instructions']+conv['pim_instructions'],'conversion count')
    require(conv['pim_instructions']==check['pim_instructions'],'PIM shape coverage')
    require([w['phase'] for w in conv['decode_windows']]==['warmup']*8+['measured']*8,'conversion phases')
    require(work['decode_input_token_ids']==ref['decode_input_token_ids'],'captured teacher differs')
    with gzip.open(cap/'mixed-v12.jsonl.gz','rt') as f:head=json.loads(f.readline(1024*1024))
    require(head['pim_capture']=='native-instruction' and head['cpu_reference_instructions_suppressed']==0 and head['omitted_pim_support']==[], 'trace instruction provenance')
    require(head['decode_windows']==conv['decode_windows'],'header/contract windows')
    # New-output checksums establish provenance once; no existing model/trace is rehashed.
    checked('new-trace-sha256',['sha256sum',cap/'native.jsonl.gz',cap/'mixed-v12.jsonl.gz',cap/'markers.jsonl'],cap,3600,
            stdout_path=cap/'trace.sha256')
    save(cap/'validation.json',dict(status='passed',at=stamp(),scope='capture/normalization coverage, not numeric certification',
        conversion=conv,capture=check,trace_metadata=metadata(cap/'mixed-v12.jsonl.gz')))
    event('FULL_TRACE_VALIDATED',instructions=conv['total_instructions'],pim_instructions=conv['pim_instructions'])

def replay():
    global PHASE
    PHASE='replay';cap=ROOT/'capture';conv=read(cap/'conversion.json');trace=cap/'mixed-v12.jsonl.gz'
    trace_meta=metadata(trace);require(sha(BINARY)==BINARY_SHA,'simulator changed')
    (ROOT/'mmu.cfg').write_bytes((SOURCE/'configs/stage510_decode_mmu.cfg').read_bytes())
    replay_root=ROOT/'replays';replay_root.mkdir()
    for case in CASES:
        f=replay_root/case;f.mkdir();cfg=read(SOURCE/'configs/stage534-singlebase'/f'{case}.json')
        cfg['scope']='New full28 DeepSeek 1.5B capture; 8 warmup + 8 measured decode; PIM-only Oracle'
        cfg['simulation']=dict(summary_only=True,max_cycles=10_000_000_000)
        cfg['physical_layout']=dict(policy='champsim',seed=None,
            **{('manifest_out' if case=='baseline' else 'manifest_in'):str(ROOT/'layout.json')})
        require(cfg['translation_prefetch']['policy']=='none','unexpected prefetch')
        save(f/'config.json',cfg)
    slots=[];cores=set()
    for cpu in (8,9):
        t=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        key=((t/'physical_package_id').read_text(),(t/'core_id').read_text());siblings=[]
        for x in (t/'thread_siblings_list').read_text().strip().split(','):
            a,_,b=x.partition('-');siblings.extend(range(int(a),int(b or a)+1))
        require(key not in cores and set(siblings)<=os.sched_getaffinity(0),'distinct physical core affinity')
        cores.add(key);slots.append(siblings)
    save(ROOT/'topology.json',slots)
    pending=CASES.copy();running={};done={};layout_ready=False
    def publish():
        if 'baseline' in done:
            base=done['baseline']
            for case,row in done.items():
                require(all(row[k]==base[k] for k in ('layout_sha256','retired','pim_instructions','cpu_requests','data_requests','full_ordering_footprint_ranges')),'same-layout/same-input pair')
                row.update(speedup=base['cycles']/row['cycles'],cycle_reduction=1-row['cycles']/base['cycles'],ipc_speedup=row['ipc']/base['ipc'])
                save(replay_root/case/'results.json',row)
        save(ROOT/'results.json',done)
    while pending or running:
        guard();require(metadata(trace)==trace_meta,'new trace changed during replay')
        for case,cpus in list(running.items()):
            p=ACTIVE[case]['proc']
            if p.poll() is None:continue
            elapsed=finish(case);f=replay_root/case;s=read(f/'replay.json')['summary'];check_summary(s,conv,case)
            done[case]=metrics(s);done[case]['host_wall_seconds']=elapsed
            save(f/'validation.json',dict(status='passed',at=stamp(),accounting=True,paired_baseline_required=True))
            slots.append(cpus);del running[case];publish();event('CASE_VALIDATED',case=case,**done[case])
        log=replay_root/'baseline/baseline.log'
        if not layout_ready and log.exists() and 'STAGE511_PROGRESS' in log.read_text():
            j=read(ROOT/'layout.json');layout_ready=True
            save(ROOT/'layout-identity.json',dict(layout_sha256=j['layout_sha256'],file_sha256=sha(ROOT/'layout.json')))
        while pending and slots and (pending[0]=='baseline' or layout_ready):
            case=pending.pop(0);cpus=slots.pop(0);f=replay_root/case
            start(case,['taskset','-c',','.join(map(str,cpus)),'/usr/bin/time','-v','-o',f/'resources.txt',
                  BINARY,f/'config.json',ROOT/'mmu.cfg',trace,f/'replay.json'],f,12*3600,env={**os.environ,**FLAGS})
            running[case]=cpus
        save(ROOT/'replay-progress.json',dict(at=stamp(),pending=pending,running=running,completed=list(done)))
        time.sleep(.5)
    require(len(done)==7,'incomplete case matrix');publish()

def run():
    global PHASE,BEGAN
    require(read(ROOT/'state.json')['status']=='prepared','refuse resume/overwrite')
    lock=(ROOT/'campaign.lock').open('x');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    BEGAN=time.monotonic()
    def interrupted(*_):raise RuntimeError('campaign interrupted')
    signal.signal(signal.SIGINT,interrupted);signal.signal(signal.SIGTERM,interrupted)
    before=read(ROOT/'driver-sha256.json')
    require(all(sha(DRIVER/name)==digest for name,digest in before.items()),'driver changed after preflight')
    try:
        wait_pilot();capture_convert();replay()
        PHASE='complete';guard(force=True)
        require(metadata(MODEL)==read(ROOT/'manifest.json')['model_metadata'],'existing model metadata changed')
        save(ROOT/'state.json',dict(status='completed',phase=PHASE,at=stamp(),validated_cases=7,
            elapsed_seconds=time.monotonic()-BEGAN,peak_sampled_process_tree_rss_bytes=PEAK))
        event('FULL_CAMPAIGN_COMPLETED',cases=7)
    except BaseException as e:
        stop_all();save(ROOT/'state.json',dict(status='failed',phase=PHASE,at=stamp(),error=str(e)))
        event('FULL_CAMPAIGN_FAILED',phase=PHASE,error=str(e));raise

if __name__=='__main__':
    require(sys.argv[1] in ('prepare','run'),'action');globals()[sys.argv[1]]()
