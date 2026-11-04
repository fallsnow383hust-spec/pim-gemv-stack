"""One persistent cgroup for new model receipt, reference and approved first capture."""
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import struct
import subprocess
import threading
import time
from datetime import datetime
from gate_probe import proc,resources
from model_transfer_protocol import receive_part

ROOT=Path(__file__).resolve().parent
GIB=2**30
ACTIVE=None
PHASE='initializing'
STOP=threading.Event()
CG=None
DEADLINE=0
RESUME1=Path(__file__).name=='model_controller_resume1.py'


def evidence(name):
    return 'resume1-'+name if RESUME1 and '/' not in name else name


def save(name,data):
    p=ROOT/evidence(name);t=p.with_suffix(p.suffix+'.tmp')
    t.write_text(json.dumps(data,indent=2)+'\n');t.replace(p)


def check_swap(sample):
    swapped=[p for p in sample['processes'] if p.get('VmSwap',0)!=0]
    if sample['swap_current']==0 and not swapped:return
    # Persist this exact sample, including external helpers, before termination.
    # Both the watcher and the run loop can fail; neither may overwrite the other.
    name=evidence(f'swap-trigger-{time.time_ns()}-{threading.get_ident()}.json')
    receipt=dict(schema='capture-swap-trigger-v1',at=time.time(),phase=PHASE,
                 service_cgroup=str(CG),active=ACTIVE,swap_current_bytes=sample['swap_current'],
                 processes_with_swap=swapped,sample=sample)
    with (ROOT/name).open('x') as out:
        json.dump(receipt,out,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
    error=AssertionError('swap')
    error.trigger_receipt=name
    raise error


def snapshot(storage=False, *, observe_task_ram=False):
    r=resources(CG);seen={p['pid'] for p in r['processes']}
    limits={n:(CG/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max']}
    if observe_task_ram:
        assert ROOT.name in ('qwen32b-timing-input-v3','qwen32b-timing-input-v4') and CG.name=='pim-'+ROOT.name+'.service'
    expected={'memory.high':'max' if observe_task_ram else str(6*GIB),
              'memory.max':'max' if observe_task_ram else str(7*GIB),'memory.swap.max':'0'}
    assert limits==expected,'cgroup limits changed'
    events=dict(line.split() for line in r['events'].splitlines())
    assert int(events.get('oom',0))==0 and int(events.get('oom_kill',0))==0,'cgroup OOM event'
    r['limits']=limits
    for p in [ROOT/evidence('upload-bridge-identity.json'),ROOT/'qwen32b-first-v1/bridge-identity.json']:
        if not p.exists():continue
        identity=json.loads(p.read_text());actual=proc(identity['pid'])
        if actual and actual['start_ticks']==identity['start_ticks'] and actual['pid'] not in seen:
            assert str(ROOT) in actual['command'],'external helper command identity'
            r['processes'].append(actual);seen.add(actual['pid'])
    for p in r['processes']:
        try:p['affinity']=sorted(os.sched_getaffinity(p['pid']))
        except ProcessLookupError:continue
        assert p['affinity']==[2],('CPU affinity',p)
    if storage:
        r['new_persistent_bytes']=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file())
        s=os.statvfs(ROOT);r['disk_available']=s.f_bavail*s.f_frsize
        assert r['new_persistent_bytes']<64*GIB,'server new persistent file cap'
        assert r['disk_available']>=32*GIB,'server disk free reserve'
        if RESUME1:
            from model_resume1 import disk_budget
            disk_budget(ROOT,r['new_persistent_bytes'])
    assert time.time()<DEADLINE,'original 24h deadline'
    rss_with_reserve=sum(p.get('VmRSS',0) for p in r['processes'])+32*1024**2
    if observe_task_ram:
        r['task_rss_plus_reserve_bytes']=rss_with_reserve
        r['task_ram_policy']='observe_only'
        if r['mem']['MemAvailable']<32*GIB:
            save('host-memory-stop.json',r)
    assert r['mem']['MemAvailable']>=32*GIB,'system memory reserve'
    check_swap(r)
    # No RAM trace files. Reserve 32MiB for bounded pipes/queues in addition to process RSS.
    if not observe_task_ram:
        assert rss_with_reserve<8*GIB,'RSS plus transport reserve'
    return r


def terminate_active():
    identity=ACTIVE
    if not identity:return
    current=proc(identity['pid'])
    if current and current['start_ticks']==identity['start_ticks'] and current['pgid']==identity['pid']:
        os.killpg(identity['pid'],signal.SIGTERM)


def watcher():
    last_storage=0
    with (ROOT/evidence('model-stage-resources.jsonl')).open('x') as audit:
        while not STOP.is_set():
            try:
                storage=time.time()-last_storage>=15
                r=snapshot(storage)
                if storage:last_storage=time.time()
                r['phase']=PHASE;audit.write(json.dumps(r,separators=(',',':'))+'\n');audit.flush()
                save('model-stage-resource-current.json',r)
            except BaseException as e:
                save('model-stage-guard-failure.json',dict(error=repr(e),phase=PHASE,at=time.time(),active=ACTIVE,
                                                        trigger_receipt=getattr(e,'trigger_receipt',None)))
                terminate_active();os.kill(os.getpid(),signal.SIGTERM);return
            STOP.wait(2)


def run(name,argv,limit):
    global ACTIVE,PHASE
    PHASE=name;started=time.time()
    d=ROOT/name;d.mkdir(exist_ok=False)
    with (d/'stdout.log').open('xb') as out,(d/'stderr.log').open('xb') as err:
        p=subprocess.Popen([str(v) for v in argv],stdin=subprocess.DEVNULL,stdout=out,stderr=err,start_new_session=True,cwd=ROOT)
        for _ in range(100):
            identity=proc(p.pid)
            if identity and identity['command']:break
            time.sleep(.01)
        assert identity and identity['pgid']==identity['sid']==p.pid
        ACTIVE=identity;save(name+'/launch.json',dict(identity=identity,argv=[str(v) for v in argv],started=started,limit_seconds=limit))
        try:
            while p.poll() is None:
                snapshot();assert time.time()-started<limit,'phase time limit';time.sleep(1)
            assert p.returncode==0,('nonzero application return',p.returncode)
            save(name+'/process-result.json',dict(status='exited_zero',returncode=p.returncode,started=started,ended=time.time(),resource=snapshot(True)))
        except BaseException as e:
            save(name+'/failure.json',dict(error=repr(e),at=time.time(),identity=identity,scene=resources(CG),
                                          scene_source='post_failure_resample',
                                          trigger_receipt=getattr(e,'trigger_receipt',None)))
            terminate_active()
            try:p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                actual=proc(p.pid)
                if actual and actual['start_ticks']==identity['start_ticks'] and actual['pgid']==p.pid:os.killpg(p.pid,signal.SIGKILL)
                p.wait(timeout=3)
            raise
        finally:ACTIVE=None


def receive(plan):
    global PHASE
    fifo=ROOT/'model-input.fifo';os.mkfifo(fifo,0o600)
    output=ROOT/'Qwen2.5-32B-Instruct-bf16.gguf';part=output.with_suffix('.gguf.partial')
    assert not output.exists() and not part.exists()
    total=plan['bytes'];offset=0;digest=hashlib.sha256();last=0
    assert total<62*GIB and total>60*GIB
    s=os.statvfs(ROOT);assert s.f_bavail*s.f_frsize>=96*GIB,'full approved startup disk reservation'
    with part.open('xb') as dest:
        def progress(received):
            nonlocal last
            global PHASE
            PHASE='receiving_model'
            if time.time()-last>=5:
                dest.flush();save('model-receive-state.json',dict(status=PHASE,bytes_received=received,total_bytes=total,prefix_sha256=digest.hexdigest(),at=time.time()));last=time.time()
        while offset<total:
            PHASE='waiting_upload'
            save('model-receive-state.json',dict(status=PHASE,bytes_received=offset,total_bytes=total,prefix_sha256=digest.hexdigest(),at=time.time()))
            with fifo.open('rb',buffering=0) as source:
                offset=receive_part(source,dest,offset,total,digest,progress)
            dest.flush();os.fsync(dest.fileno())
        assert digest.hexdigest()==plan['sha256'],'model transfer SHA256 mismatch'
    part.rename(output)
    save('model-receive-state.json',dict(status='verified',bytes_received=total,total_bytes=total,sha256=digest.hexdigest(),path=str(output),at=time.time()))
    return output


def main():
    global CG,DEADLINE,PHASE
    assert ROOT.name=='qwen32b-capture-20261102-v1'
    os.sched_setaffinity(0,{2})
    DEADLINE=datetime.fromisoformat(json.loads((ROOT/'AUTHORIZATION.json').read_text())['deadline_utc']).timestamp()
    CG=Path('/sys/fs/cgroup')/next(x[3:].lstrip('/') for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::'))
    if RESUME1:
        from model_resume1 import preflight,UNIT
        assert CG==Path('/sys/fs/cgroup/system.slice')/UNIT and os.getuid()==os.geteuid()==1001
        preflight(ROOT)
        signal.setitimer(signal.ITIMER_REAL, max(.001, DEADLINE-time.time()))
    else:assert CG.name=='pim-qwen32b-first-20261102.service'
    assert {n:(CG/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max']}=={'memory.high':str(6*GIB),'memory.max':str(7*GIB),'memory.swap.max':'0'}
    assert resource.getrlimit(resource.RLIMIT_AS)==(128*GIB,128*GIB)
    with (ROOT/evidence('model-controller.once')).open('x') as f:f.write(str(os.getpid()))
    save('model-controller-identity.json',dict(identity=proc(os.getpid()),cgroup=str(CG),deadline_epoch=DEADLINE))
    expected={
        ROOT/'reference-build/stage510-decode':'04cbe439486dbcb660544eabd7a205a7b628564936757765411da41683d52e0f',
        ROOT/'capture-build/stage513-decode':'a120c9b22f096770f1e1814b47faff17eb1e55d1bf6708e954ad5a0915c7adb1',
        ROOT/'source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so':'41fb6faa3851bbf7fd42326b64972ed55478f38ef8de47e7cc2e86ada41219e0'}
    for path,digest in expected.items():assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,('frozen new binary SHA',str(path))
    threading.Thread(target=watcher,daemon=True).start()
    if RESUME1:
        from model_resume1 import receive_existing
        def phase(value):
            global PHASE
            PHASE=value
        model=receive_existing(ROOT,save,snapshot,phase)
    else:model=receive(json.loads((ROOT/'model-transfer-plan.json').read_text()))
    contract=json.loads((ROOT/'qwen32b-input-contract.json').read_text())
    assert contract['layers']==64 and len(contract['prompt_token_ids'])==55 and len(contract['teacher_token_ids'])==2
    (ROOT/'qwen32b-prompt.ids').write_text(' '.join(map(str,contract['prompt_token_ids']))+'\n')
    (ROOT/'qwen32b-teacher.ids').write_text(' '.join(map(str,contract['teacher_token_ids']))+'\n')
    common=['--model',model,'--prompt-token-ids',ROOT/'qwen32b-prompt.ids','--teacher-forcing-file',ROOT/'qwen32b-teacher.ids','--expected-prompt-tokens','55','--warmup','1','--measured','1','--kv-cache-f32']
    os.environ['PIM_STAGE512_NATIVE_GEMV']='0'
    for n in ['PIM_STAGE512_VERIFY_GEMV','PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT']:os.environ.pop(n,None)
    d=ROOT/'qwen32b-reference'
    run('qwen32b-reference',[ROOT/'reference-build/stage510-decode',*common,'--output',d/'workload.json','--routing-output',d/'routing.json','--logits-output',d/'logits.f32'],2*3600)
    w=json.loads((d/'workload.json').read_text());assert w['passed'] and w['completed_decode_tokens']==2 and w['context_capacity']==256 and w['threads']==1 and w['gpu_layers']==0 and w['kv_cache_type']=='f32'
    assert w['prompt_token_ids']==contract['prompt_token_ids'] and w['decode_input_token_ids']==contract['teacher_token_ids']
    PHASE='reference_complete_waiting_capture'
    save('model-stage-state.json',dict(status=PHASE,at=time.time(),reference_workload=w))
    while not (ROOT/'capture-request.json').exists():snapshot();time.sleep(2)
    request=json.loads((ROOT/'capture-request.json').read_text());assert request['scope']=='first_sampled_input_no_formal_timing_matrix' and request['model_sha256']==json.loads((ROOT/'model-transfer-plan.json').read_text())['sha256']
    # The requester independently verifies input/reference/resources and preserves numeric failures.
    assert request['compatibility_preservation_passed'] and request['strict_cpu_pim_numeric_failure_preserved']
    r=ROOT/'qwen32b-first-v1';assert r.is_dir() and (r/'selected.fifo').exists()
    os.environ['PIM_STAGE512_NATIVE_GEMV']='1'
    pin='/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin'
    tool=ROOT/'source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so'
    run('qwen32b-capture',[pin,'-t',tool,'-native_boundaries','1','-sample_layers','64','-inventory_output',r/'inventory.json','-t','4000000000','-o',r/'selected.fifo','-marker_output',r/'markers.jsonl','--',ROOT/'capture-build/stage513-decode',*common,'--traced','--output',r/'workload.json','--routing-output',r/'routing.json','--final-logits-output',r/'final-logits.f32'],6*3600)
    PHASE='capture_process_complete_pending_independent_acceptance'
    save('model-stage-state.json',dict(status=PHASE,at=time.time(),resource=snapshot(True)))
    STOP.set()


if __name__=='__main__':
    try:main()
    except BaseException as e:
        save('model-controller-failure.json',dict(error=repr(e),phase=PHASE,at=time.time(),active=ACTIVE));terminate_active();STOP.set();raise
