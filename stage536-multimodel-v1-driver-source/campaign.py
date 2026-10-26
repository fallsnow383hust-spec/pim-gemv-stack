"""Model-specific bounded capture/conversion and parallel Stage534 Oracle jobs.

No simulator change, no restart, no deletion of traces, no implicit budget raise.
"""
import argparse
import fcntl
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time
from audit import BASE, MODELS, GIB, header

sys.dont_write_bytecode=True
DRIVER=Path(__file__).resolve().parent
OLD=BASE/'stage535-llm-oracle-v1-driver-source/campaign.py'
module_spec=importlib.util.spec_from_file_location('stage535_validation',OLD)
common=importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(common)
read,save,sha,require,stamp,metadata=common.read,common.save,common.sha,common.require,common.stamp,common.metadata
sys.path.insert(0,str(BASE/'stage534-validation-r1/stage534-split-pim-v1-driver-source'))
import linux_gate as guard

REFERENCE=BASE/'stage513-build-v1/stage513-reference'
CAPTURE=BASE/'stage513-build-v1/llama-build/stage513-decode'
PIN=Path('/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin')
TOOL=BASE/'stage513-source-v1/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so'
CHECKER=BASE/'stage513-source-v1/scripts/check_stage513_capture.py'
AS_GIB={'smollm2-17b':12,'qwen25-7b':24,'qwen25-14b':40}
MODEL_RAM={'smollm2-17b':5,'qwen25-7b':17,'qwen25-14b':31}

def validate_reference(work,route,c):
    require(work['passed'] and work['completed_decode_tokens']==2,'reference completion')
    require(work['warmup_decode_tokens']==work['measured_decode_tokens']==1,'1+1 scope')
    require(work['context_capacity']==256 and work['threads']==1 and work['kv_cache_type']=='f32','workload settings')
    require(work['prompt_token_ids']==c['prompt_token_ids'] and work['decode_input_token_ids']==c['teacher_token_ids'][:2],'input mismatch')
    require(route['overflow']==0,'routing overflow')
    for phase in ('warmup_decode','measured_decode'):
        rows=[r for r in route['records'] if r['route']=='pim_bf16_gemv' and r['phase']==phase]
        require(all(r['tokens']==r['batches']==1 for r in rows),'non-GEMV route')
        require(sum(r['calls'] for r in rows)==c['gemv_calls_per_decode'],'all-layer calls')
        require(sum(((r['reduction']+31)//32)*((r['outputs']+31)//32)*r['calls'] for r in rows)==c['tiles_per_decode'],'all-layer tiles')

def validate_capture(check,c):
    require(check['decode_windows']==2,'capture window count')
    require(check['pim_invocations']==2*c['gemv_calls_per_decode'],'captured GEMV count')
    require(check['pim_instructions']==2*c['tiles_per_decode'],'captured PIM count')

def validate_conversion(conv,c):
    require(conv['native_pim_validation']['status']=='passed','native producer/operand validation')
    require(conv['total_instructions']==conv['cpu_instructions']+conv['pim_instructions'],'instruction conservation')
    require(conv['pim_instructions']==2*c['tiles_per_decode'],'conversion coverage')
    require([w['phase'] for w in conv['decode_windows']]==['warmup','measured'],'conversion phases')
    require(0<conv['measurement_begin_event_seq']<conv['total_instructions'],'measurement boundary')

def model_args(folder,name):
    return ['--model',MODELS[name],'--prompt-token-ids',folder/'prompt.ids','--expected-prompt-tokens','55',
            '--teacher-forcing-file',folder/'teacher.ids','--warmup','1','--measured','1','--kv-cache-f32']

def limited_budget():
    return dict(approved=True,authorization='2026-10-26 user requested larger models and parallel runs; this subset stays within previous memory/storage limits',
        limits=dict(new_storage_gib=4,disk_reserve_gib=115,cumulative_storage_gib=55,aggregate_rss_gib=12,
            mem_available_reserve_gib=16,process_swap_bytes=0,max_replay_concurrency=4,native_file_gib=2,mixed_file_gib=3,
            per_case_hours=12,capture_hours=3,conversion_hours=6,campaign_hours=24))

def topology(cpus):
    rows=[];seen=set();allowed=os.sched_getaffinity(0)
    for cpu in cpus:
        p=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        core=((p/'physical_package_id').read_text().strip(),(p/'core_id').read_text().strip())
        siblings=[]
        for token in (p/'thread_siblings_list').read_text().strip().split(','):
            a,_,b=token.partition('-');siblings.extend(range(int(a),int(b or a)+1))
        require(core not in seen and set(siblings)<=allowed,'distinct available physical cores')
        rows.append(siblings);seen.add(core)
    return rows

def prepare(root,names,budget_path=None,wait_for=None):
    require(root.parent==BASE and root.name.startswith('stage536-'),'campaign root')
    require(not root.exists(),'refuse overwrite/restart')
    budget=read(budget_path) if budget_path else limited_budget()
    require(budget['approved'] is True,'resource approval is required')
    require(budget_path is not None or names==['smollm2-17b'],'old-limit subset must be 1.7B only')
    limits=budget['limits'];before=guard.resources(BASE)
    if wait_for is not None:
        require(wait_for.parent==BASE and wait_for.name=='stage536-smollm17-pilot-v1','known prerequisite only')
        require(read(wait_for/'state.json')['status'] in ('prepared','running','completed'),'prerequisite failed')
    require(before['disk_free'] >= (limits['disk_reserve_gib']+limits['new_storage_gib'])*GIB,'full storage headroom before launch')
    require(before['stage_storage']+limits['new_storage_gib']*GIB < limits['cumulative_storage_gib']*GIB,'cumulative headroom')
    require(before['mem_available'] >= 20*GIB,'initial memory headroom')
    require(sha(common.BINARY)==common.BINARY_SHA,'frozen simulator hash')
    require(read(BASE/'stage534-validation-r1/logs-release-r2/verification.json')['status']=='passed','Release acceptance')
    require(read(BASE/'stage534-validation-r1/logs-asan-r1/verification.json')['status']=='passed','ASan acceptance')
    contracts=read(DRIVER/'contracts.json');models={}
    for name in names:
        h=header(MODELS[name]);c=contracts[name]
        require(h['layers']==c['layers'] and h['model_bytes']==c['bytes'],'model metadata identity')
        require(h['expected_pim_tiles_per_decode']==c['tiles_per_decode'],'model tile identity')
        models[name]=dict(contract=c,metadata=metadata(MODELS[name]),gguf_header=h)
    slots=topology(list(range(22,22+limits['max_replay_concurrency'])))
    topology([16,17,18,19,20,21]+list(range(22,22+limits['max_replay_concurrency'])))
    watched=[REFERENCE,CAPTURE,PIN,TOOL,CHECKER,OLD,
             BASE/'stage513-source-v1/pimstack/native_pim_trace.py',
             BASE/'stage534-validation-r1/stage534-split-pim-v1-driver-source/linux_gate.py']
    frozen={str(p):sha(p) for p in watched}
    root.mkdir()
    for name in names:
        d=root/name;d.mkdir();cap=d/'capture';cap.mkdir();(cap/'reference').mkdir()
        c=models[name]['contract']
        for kind,ids in [('prompt',c['prompt_token_ids']),('teacher',c['teacher_token_ids'][:2])]:
            (cap/(kind+'.ids')).write_text('\n'.join(map(str,ids))+'\n')
        save(d/'contract.json',c)
    save(root/'manifest.json',dict(schema='stage536-multimodel-pilot-v1',at=stamp(),budget=budget,
        models=models,cases=common.CASES,slots=slots,resources_before=before,frozen_tools=frozen,
        binary_sha256=common.BINARY_SHA,full_8p8=False,warmup=1,measured=1,
        prerequisite=str(wait_for) if wait_for is not None else None,
        numeric_scope='finite output, fixed inputs, complete native shape/producer coverage; no independent full-logit certification'))
    save(root/'driver-sha256.json',{p.name:sha(p) for p in DRIVER.iterdir() if p.suffix in ('.py','.json')})
    save(root/'state.json',dict(status='prepared',at=stamp()))
    print(json.dumps(dict(status='prepared',root=str(root),models=names,limits=limits)),flush=True)

class Campaign:
    def __init__(self,root):
        self.root=root;self.manifest=read(root/'manifest.json');self.lim=self.manifest['budget']['limits']
        self.jobs={};self.states={n:'pending_reference' for n in self.manifest['models']}
        self.slots=self.manifest['slots'].copy();self.replays={};self.completed={n:{} for n in self.states}
        self.started=time.monotonic();self.peak=0;self.last_disk=-100;self.resources={}
        self.capture_slots=[(18,19),(20,21)];self.convert_slots=[16,17];self.live_rss=0

    def event(self,event,**kw):
        row=dict(at=stamp(),event=event,**kw)
        with (self.root/'events.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
        print(json.dumps(row),flush=True)

    def guard(self,force=False):
        require(not (self.root/'STOP').exists(),'STOP requested')
        require(time.monotonic()-self.started<self.lim['campaign_hours']*3600,'campaign deadline')
        if force or time.monotonic()-self.last_disk>5:
            r=guard.resources(BASE)
            size=sum((Path(d)/f).stat().st_size for d,dirs,files in os.walk(self.root) for f in files
                if (Path(d)/f).is_file() and not (Path(d)/f).is_symlink())
            require(r['disk_free']>=self.lim['disk_reserve_gib']*GIB,'disk reserve')
            require(r['stage_storage']<self.lim['cumulative_storage_gib']*GIB,'cumulative storage')
            require(size<self.lim['new_storage_gib']*GIB,'new storage cap')
            require(r['mem_available']>=self.lim['mem_available_reserve_gib']*GIB,'system memory reserve')
            r['new_task_bytes']=size;self.resources=r;self.last_disk=time.monotonic()
            save(self.root/'resources-current.json',r)
        usage=[guard.process_rss(j['proc'].pid) for j in self.jobs.values()]
        self.live_rss=sum(x[0] for x in usage);swap=sum(x[1] for x in usage);self.peak=max(self.peak,self.live_rss)
        require(self.live_rss<self.lim['aggregate_rss_gib']*GIB and swap==0,'task RSS/swap guard')
        for key,j in self.jobs.items():
            require(time.monotonic()-j['start']<j['timeout'],key+' timeout')
            rc=j['proc'].poll()
            require(rc is None or rc==0,key+' failed: '+str(rc))
        save(self.root/'state.json',dict(status='running',at=stamp(),controller_pid=os.getpid(),
            stages=self.states,active=list(self.jobs),completed={n:list(v) for n,v in self.completed.items()},
            elapsed_seconds=time.monotonic()-self.started,peak_tree_rss_bytes=self.peak))

    def can_admit(self,ram):
        self.guard(force=True)
        reserved=sum(j['ram'] for j in self.jobs.values())
        return reserved+ram<self.lim['aggregate_rss_gib'] and self.resources['mem_available']>(self.lim['mem_available_reserve_gib']+ram+2)*GIB

    def start(self,key,cmd,folder,timeout,ram=1,as_gib=12,file_gib=.5,env=None,output=None,slot=None):
        self.guard(force=True)
        def limits():
            if as_gib is not None:resource.setrlimit(resource.RLIMIT_AS,(int(as_gib*GIB),)*2)
            resource.setrlimit(resource.RLIMIT_FSIZE,(int(file_gib*GIB),)*2)
            resource.setrlimit(resource.RLIMIT_CORE,(0,0))
        stem=key.replace(':','-');log=folder/(stem+'.log')
        with (output or log).open('xb') as f:
            if output:
                with log.open('xb') as err:
                    p=subprocess.Popen(list(map(str,cmd)),stdin=subprocess.DEVNULL,stdout=f,stderr=err,
                        start_new_session=True,preexec_fn=limits,env=env)
            else:
                p=subprocess.Popen(list(map(str,cmd)),stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,
                    start_new_session=True,preexec_fn=limits,env=env)
        ticks=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()[19]
        row=dict(pid=p.pid,pgid=p.pid,start_ticks=ticks,command=list(map(str,cmd)),at=stamp())
        save(folder/(stem+'.process.json'),row)
        self.jobs[key]=dict(proc=p,start=time.monotonic(),timeout=timeout,ram=ram,slot=slot,folder=folder)
        self.event('PROCESS_STARTED',job=key,pid=p.pid)

    def finish(self,key):
        j=self.jobs[key];p=j['proc']
        require(p.poll() is not None and p.returncode==0,key+' failed: '+str(p.returncode))
        elapsed=time.monotonic()-j['start'];del self.jobs[key]
        self.event('PROCESS_COMPLETED',job=key,seconds=elapsed)
        return j,elapsed

    def stop(self):
        for j in self.jobs.values():
            p=j['proc']
            if p.poll() is None:
                require(os.getpgid(p.pid)==p.pid and os.getsid(p.pid)==p.pid,'owned group before stop')
                os.killpg(p.pid,signal.SIGTERM)
        for j in self.jobs.values():
            p=j['proc']
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)

    def setup_replays(self,name):
        folder=self.root/name;cap=folder/'capture';conv=read(cap/'conversion.json')
        validate_conversion(conv,self.manifest['models'][name]['contract'])
        trace=cap/'mixed-v12.jsonl.gz'
        with gzip.open(trace,'rt') as f:h=json.loads(f.readline(1024**2))
        require(h['pim_capture']=='native-instruction' and h['cpu_reference_instructions_suppressed']==0 and h['omitted_pim_support']==[],'native provenance')
        require(h['decode_windows']==conv['decode_windows'],'header windows')
        (folder/'mmu.cfg').write_bytes((common.SOURCE/'configs/stage510_decode_mmu.cfg').read_bytes())
        rr=folder/'replays';rr.mkdir()
        for case in common.CASES:
            d=rr/case;d.mkdir();cfg=read(common.SOURCE/'configs/stage534-singlebase'/f'{case}.json')
            cfg['scope']=name+' full-layer 1+1 short-window pilot; PIM-only Oracle'
            cfg['simulation']=dict(summary_only=True,max_cycles=10_000_000_000)
            cfg['physical_layout']=dict(policy='champsim',seed=None,
                **{('manifest_out' if case=='baseline' else 'manifest_in'):str(folder/'layout.json')})
            require(cfg['translation_prefetch']['policy']=='none','unexpected prefetch')
            save(d/'config.json',cfg)
        self.replays[name]=dict(pending=common.CASES.copy(),layout_ready=False,trace_metadata=metadata(trace),contract=conv)
        save(cap/'validation.json',dict(status='passed',at=stamp(),capture=read(cap/'capture-check.json'),conversion=conv))
        self.states[name]='replay';self.event('TRACE_VALIDATED',model=name,total_instructions=conv['total_instructions'])

    def publish(self,name):
        done=self.completed[name]
        if 'baseline' in done:
            b=done['baseline']
            for case,v in done.items():
                require(all(v[k]==b[k] for k in ('retired','pim_instructions','cpu_requests','data_requests','full_ordering_footprint_ranges','layout_sha256')),'paired input/layout identity')
                v.update(speedup=b['cycles']/v['cycles'],cycle_reduction=1-v['cycles']/b['cycles'],ipc_speedup=v['ipc']/b['ipc'])
                save(self.root/name/'replays'/case/'results.json',v)
        save(self.root/name/'results.json',done)
        save(self.root/'results.json',self.completed)

    def advance(self):
        # Larger captures start first when admitted. At most one 14B weight load;
        # the two smaller captures may overlap only after memory admission.
        ordered=sorted(self.states,key=lambda n:-MODEL_RAM[n])
        for name in ordered:
            folder=self.root/name;cap=folder/'capture';stage=self.states[name]
            c=self.manifest['models'][name]['contract']
            require(metadata(MODELS[name])==self.manifest['models'][name]['metadata'],'model changed')
            key=name+':'+stage
            if stage=='pending_reference' and self.capture_slots and self.can_admit(MODEL_RAM[name]):
                slot=self.capture_slots.pop(0)
                cmd=['taskset','-c',slot[0],'/usr/bin/time','-v','-o',cap/'reference/resources.txt',REFERENCE,
                     *model_args(cap,name),'--output',cap/'reference/workload.json','--routing-output',cap/'reference/routing.json']
                self.start(name+':reference',cmd,cap/'reference',1800,ram=MODEL_RAM[name],as_gib=AS_GIB[name],
                    env={**os.environ,'PIM_STAGE512_NATIVE_GEMV':'0'},slot=slot)
                self.states[name]='reference'
            elif stage=='reference' and self.jobs[key]['proc'].poll() is not None:
                j,_=self.finish(key)
                validate_reference(read(cap/'reference/workload.json'),read(cap/'reference/routing.json'),c)
                slot=j['slot'];fifo=cap/'native.fifo';os.mkfifo(fifo)
                self.start(name+':gzip',['taskset','-c',slot[1],'bash','-c','exec gzip -6 -n < "$1"','stage536',fifo],cap,
                    self.lim['capture_hours']*3600,ram=.1,as_gib=1,file_gib=self.lim['native_file_gib'],output=cap/'native.jsonl.gz')
                env={k:v for k,v in os.environ.items() if k not in ('PIM_TRACE_DECODE_INDEX','PIM_STAGE512_VERIFY_GEMV','PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT')}
                env.update(PIM_TRACE_DRIVER_ROI='1',PIM_STAGE512_NATIVE_GEMV='1')
                self.start(name+':capture',['taskset','-c',slot[0],'/usr/bin/time','-v','-o',cap/'capture-resources.txt',PIN,'-t',TOOL,
                    '-native_boundaries','1','-t','2000000000','-o',fifo,'-marker_output',cap/'markers.jsonl','--',CAPTURE,
                    *model_args(cap,name),'--traced','--output',cap/'workload.json','--routing-output',cap/'routing.json'],
                    cap,self.lim['capture_hours']*3600,ram=MODEL_RAM[name],as_gib=None,env=env,slot=slot)
                self.states[name]='capture'
            elif stage=='capture' and self.jobs[key]['proc'].poll() is not None and self.jobs[name+':gzip']['proc'].poll() is not None:
                j,_=self.finish(key);self.finish(name+':gzip');self.capture_slots.append(j['slot'])
                fifo=cap/'native.fifo';require(fifo.is_fifo(),'FIFO identity');fifo.unlink()
                self.start(name+':capture_check',['python3','-B',CHECKER,cap],cap,300)
                self.states[name]='capture_check'
            elif stage=='capture_check' and self.jobs[key]['proc'].poll() is not None:
                self.finish(key);validate_capture(read(cap/'capture-check.json'),c)
                self.states[name]='pending_conversion'
            elif stage=='pending_conversion' and self.convert_slots and self.can_admit(2):
                cpu=self.convert_slots.pop(0)
                self.start(name+':conversion',['taskset','-c',cpu,'/usr/bin/time','-v','-o',cap/'conversion-resources.txt',
                    'python3','-B',DRIVER/'convert.py',cap],cap,self.lim['conversion_hours']*3600,ram=2,
                    file_gib=self.lim['mixed_file_gib'],output=cap/'conversion.json',slot=cpu)
                self.states[name]='conversion'
            elif stage=='conversion' and self.jobs[key]['proc'].poll() is not None:
                j,_=self.finish(key);self.convert_slots.append(j['slot'])
                validate_conversion(read(cap/'conversion.json'),c)
                self.start(name+':compressed_check',['gzip','--test',cap/'native.jsonl.gz',cap/'mixed-v12.jsonl.gz'],cap,3600)
                self.states[name]='compressed_check'
            elif stage=='compressed_check' and self.jobs[key]['proc'].poll() is not None:
                self.finish(key)
                self.start(name+':checksums',['sha256sum',cap/'native.jsonl.gz',cap/'mixed-v12.jsonl.gz',cap/'markers.jsonl'],cap,3600,output=cap/'trace.sha256')
                self.states[name]='checksums'
            elif stage=='checksums' and self.jobs[key]['proc'].poll() is not None:
                self.finish(key);self.setup_replays(name)
        for name,rr in self.replays.items():
            folder=self.root/name;trace=folder/'capture/mixed-v12.jsonl.gz'
            require(metadata(trace)==rr['trace_metadata'],'trace changed during replay')
            for case in common.CASES:
                key=name+':replay:'+case
                if key in self.jobs and self.jobs[key]['proc'].poll() is not None:
                    j,elapsed=self.finish(key);d=folder/'replays'/case
                    summary=read(d/'replay.json')['summary'];common.check_summary(summary,rr['contract'],case)
                    self.completed[name][case]=dict(common.metrics(summary),host_wall_seconds=elapsed)
                    save(d/'validation.json',dict(status='passed',at=stamp(),scope='all-layer 1+1 pilot; same input/layout'))
                    self.slots.append(j['slot']);self.publish(name);self.event('CASE_VALIDATED',model=name,case=case)
            log=folder/'replays/baseline'/f'{name}-replay-baseline.log'
            if not rr['layout_ready'] and log.exists() and 'STAGE511_PROGRESS' in log.read_text():
                layout=read(folder/'layout.json');rr['layout_ready']=True
                save(folder/'layout-identity.json',dict(layout_sha256=layout['layout_sha256'],file_sha256=sha(folder/'layout.json')))
            while rr['pending'] and self.slots and (rr['pending'][0]=='baseline' or rr['layout_ready']):
                ram=2 if name=='smollm2-17b' else 4
                if not self.can_admit(ram):break
                case=rr['pending'].pop(0);slot=self.slots.pop(0);d=folder/'replays'/case
                self.start(name+':replay:'+case,['taskset','-c',','.join(map(str,slot)),'/usr/bin/time','-v','-o',d/'resources.txt',
                    common.BINARY,d/'config.json',folder/'mmu.cfg',trace,d/'replay.json'],d,self.lim['per_case_hours']*3600,
                    ram=ram,env={**os.environ,**common.FLAGS},slot=slot)
            if len(self.completed[name])==7:self.states[name]='completed'

    def run(self):
        require(read(self.root/'state.json')['status']=='prepared','refuse restart')
        require(self.manifest['budget']['approved'] is True,'budget not approved')
        require(sha(common.BINARY)==common.BINARY_SHA,'simulator changed')
        require(all(sha(p)==h for p,h in self.manifest['frozen_tools'].items()),'frozen tool changed')
        require(all(sha(DRIVER/n)==h for n,h in read(self.root/'driver-sha256.json').items()),'driver changed')
        lock=(self.root/'campaign.lock').open('x');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def interrupted(*_):raise RuntimeError('controller interrupted')
        signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
        try:
            if self.manifest.get('prerequisite'):
                prerequisite=Path(self.manifest['prerequisite'])
                while True:
                    previous=read(prerequisite/'state.json')
                    if previous['status']=='completed':
                        require(previous['validated_cases']==7,'prerequisite case count')
                        break
                    require(previous['status']=='running','prerequisite not running or failed')
                    launch=read(prerequisite/'launch.json');proc=Path(f"/proc/{launch['pid']}")
                    require(proc.exists(),'prerequisite controller disappeared')
                    require(proc.joinpath('stat').read_text().split(') ',1)[1].split()[19]==launch['start_ticks'],'stale prerequisite PID')
                    require(str(prerequisite) in proc.joinpath('cmdline').read_text(),'prerequisite command identity')
                    self.guard()
                    save(self.root/'state.json',dict(status='waiting_for_prerequisite',at=stamp(),controller_pid=os.getpid(),prerequisite=str(prerequisite)))
                    time.sleep(5)
                self.event('PREREQUISITE_PASSED',path=str(prerequisite))
            while not all(s=='completed' for s in self.states.values()):
                self.guard();self.advance();time.sleep(.5)
            self.guard(force=True)
            save(self.root/'state.json',dict(status='completed',at=stamp(),models=list(self.states),
                validated_cases=7*len(self.states),elapsed_seconds=time.monotonic()-self.started,peak_tree_rss_bytes=self.peak))
            self.event('CAMPAIGN_COMPLETED',cases=7*len(self.states))
        except BaseException as e:
            self.stop();save(self.root/'state.json',dict(status='failed',at=stamp(),error=str(e),stages=self.states))
            self.event('CAMPAIGN_FAILED',error=str(e));raise

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['prepare','run'])
    p.add_argument('root',type=Path);p.add_argument('--models',nargs='+',choices=list(MODELS),default=['smollm2-17b'])
    p.add_argument('--budget',type=Path);p.add_argument('--wait-for',type=Path);a=p.parse_args();root=a.root.resolve()
    if a.action=='prepare':prepare(root,a.models,a.budget,a.wait_for.resolve() if a.wait_for else None)
    else:Campaign(root).run()
