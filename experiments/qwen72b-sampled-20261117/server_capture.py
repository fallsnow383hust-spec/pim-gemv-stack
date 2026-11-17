"""Start and check the layer-selected native 72B capture in its private server tmpfs."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

ROOT = Path('/tmp/pim-qwen72b-sampled-20261117')
DATA = ROOT / 'capture'
FIFO = DATA / 'selected.fifo'
MODEL = ROOT / 'model/Qwen2.5-72B-Instruct-bf16.gguf'
ATTEMPT = '-r2' if (ROOT/'attempt-r2.json').is_file() else ''
CAPTURE = 'pim-qwen72b-sampled-capture-20261117' + ATTEMPT
STREAM = 'pim-qwen72b-sampled-stream-20261117' + ATTEMPT
PREVIOUS = 'pim-qwen32b-full64-capture-20261117.service'
GIB = 1 << 30
PROJECTIONS = ((8192,8192),(8192,1024),(8192,1024),(8192,8192),
               (8192,29568),(8192,29568),(29568,8192))
HEAD = (8192,152064)
SHAPES = PROJECTIONS * 80 + (HEAD,)
PIM_PER_TOKEN = sum((m//32)*(k//32) for m,k in SHAPES)
MAX_ARCHIVE = 16 * GIB


def need(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_bytes())


def save(path, value):
    temp = path.with_suffix(path.suffix + '.writing')
    temp.write_text(json.dumps(value,indent=2) + '\n')
    temp.replace(path)


def sha(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def available():
    with open('/proc/meminfo') as lines:
        return next(int(line.split()[1])*1024 for line in lines if line.startswith('MemAvailable:'))


def fs(path):
    return subprocess.check_output(['findmnt','-n','-o','FSTYPE','-T',str(path)],text=True).strip()


def limits(name,core):
    need(Path.cwd()==ROOT and fs(ROOT)=='tmpfs' and ROOT.stat().st_uid==os.getuid(),'wrong workspace')
    cg = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
    need(cg.name==name+'.service' and os.sched_getaffinity(0)=={core},'wrong unit/core')
    need((cg/'memory.max').read_text().strip()==str(20*GIB) and
         (cg/'memory.swap.max').read_text().strip()=='0','wrong cgroup memory bounds')
    return cg


def resource_check(cg):
    free = available()
    need(free >= 16*GIB and int((cg/'memory.swap.current').read_text())==0,'memory reserve or task swap reached')
    need(shutil.disk_usage(ROOT).free >= GIB,'server tmpfs reserve reached')
    return free


def unit_args(name,core,mode):
    return ['systemd-run','--user','--unit='+name,'-p','WorkingDirectory='+str(ROOT),
            '-p','CPUQuota=100%','-p','MemoryMax='+str(20*GIB),'-p','MemorySwapMax=0',
            '-p','LimitAS='+str(192*GIB if mode=='capture' else 2*GIB),
            '-p','LimitCORE=0','-p','UMask=0077','-p','Nice=10',
            '/usr/bin/taskset','-c',str(core),'/usr/bin/python3','-B',str(ROOT/'server_capture.py'),mode]


def start():
    need(Path.cwd()==ROOT and fs(ROOT)=='tmpfs' and ROOT.stat().st_uid==os.getuid(),'wrong workspace')
    need(not DATA.exists(),'existing 72B capture must be inspected first')
    DATA.mkdir(mode=0o700)
    os.mkfifo(FIFO,0o600)
    subprocess.run(unit_args(CAPTURE,2,'capture'),check=True)


def wait_turn():
    while True:
        state = subprocess.check_output(['systemctl','--user','show','-p','ActiveState','--value',PREVIOUS],text=True).strip()
        free = available()
        receiver = (ROOT/'stream-ready.json').is_file()
        need(not (ROOT/'stream-failure.json').is_file(),'selected stream receiver failed')
        if state in ('inactive','failed') and free>=33*GIB and receiver:
            return
        save(DATA/'state.json',dict(status='queued',time=now(),capture_32b=state,host_available=free,
                                    receiver_ready=receiver,admission=33*GIB))
        time.sleep(8)


def capture_argv():
    plan = load(ROOT/'capture-plan.json')['capture']
    argv = list(plan['capture_argv'])
    # Freeze the collector, executable, prompt and generated token sequence of the 32B control.
    for name, digest in [(argv[0],'ad8d05780cbd77bd1fee2503c6797c78193a79f37f5dd6ec386804c5fffec323'),
            (argv[argv.index('-t')+1],plan['pintool_sha256']),
            (argv[argv.index('--')+1],plan['capture_binary_sha256']),
            (argv[argv.index('--prompt-token-ids')+1],'ec1d7535fd97ae214bbc43bcefaded707f26fd1dafe0a2d642650a81ad90f5b4'),
            (argv[argv.index('--teacher-forcing-file')+1],'ae256905fa54537d795e24602e4cec9a50034d35acaf29a078dd49fa249ad06f')]:
        need(sha(Path(name))==digest,'changed native capture input '+Path(name).name)
    profile = load(ROOT/'model-input.json')
    need(profile['tensor_count']==963 and profile['revision']=='495f39366efef23836d0cfae4fbe635880d2be31','wrong model')
    need(fs(MODEL)=='fuse.sshfs' and MODEL.stat().st_size==profile['gguf_virtual_bytes'],'wrong model mount')
    with MODEL.open('rb') as src:
        need(hashlib.sha256(src.read(profile['header_bytes'])).hexdigest()==profile['header_sha256'],'invalid GGUF directory')
    for flag,value in [('-sample_layers','80'),('--model',MODEL),('-o',FIFO),('-marker_output',DATA/'markers.jsonl'),
            ('-inventory_output',DATA/'inventory.json'),('--output',DATA/'workload.json'),('--routing-output',DATA/'routing.json')]:
        argv[argv.index(flag)+1]=str(value)
    env={**os.environ, **plan['capture_env'], 'TMPDIR':str(DATA),'TMP':str(DATA),'TEMP':str(DATA),
         'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','PYTHONDONTWRITEBYTECODE':'1'}
    for key in plan['unset_env']:
        env.pop(key,None)
    return argv,env


def capture():
    cg = limits(CAPTURE,2)
    wait_turn()
    save(DATA/'state.json',dict(status='checking_model',time=now(),invocation=os.environ.get('INVOCATION_ID')))
    argv,env = capture_argv()
    run = dict(start=now(),argv=argv,core=2,sample_layers=80,invocation=os.environ.get('INVOCATION_ID'),
               host_reserve=16*GIB,memory_max=20*GIB,swap_max=0,virtual_address_limit=192*GIB)
    save(DATA/'launch.json',run)
    with (DATA/'pin.log').open('xb') as log:
        child=subprocess.Popen(argv,cwd=DATA,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            while child.poll() is None:
                free=resource_check(cg)
                need(not (ROOT/'stream-failure.json').exists(),'archive receiver failed')
                save(DATA/'state.json',dict(status='capturing',start=run['start'],time=now(),pid=child.pid,host_available=free))
                time.sleep(3)
            need(child.returncode==0,'Pin exit '+str(child.returncode))
        finally:
            if child.poll() is None:
                child.terminate()
                try: child.wait(8)
                except subprocess.TimeoutExpired: child.kill();child.wait()
    for _ in range(90):
        if (DATA/'stream.json').is_file(): break
        need(not (ROOT/'stream-failure.json').exists(),'compressor failed')
        time.sleep(1)
    stream=load(DATA/'stream.json')
    markers=[json.loads(line) for line in (DATA/'markers.jsonl').read_bytes().splitlines()]
    inv=load(DATA/'inventory.json')
    workload=load(DATA/'workload.json')
    calls=[(r['m'],r['k']) for r in markers if r['event']=='PIM_GEMV_BEGIN']
    need(calls==list(SHAPES)*2 and len(calls)==1122,'72B projection boundaries')
    last=markers[-1]
    need(last['event']=='TRACE_SUMMARY' and last['roi_closed'] and not last['collector_failed']
         and last['application_exit_code']==0 and not last['single_thread_violations'] and not last['core_migrations']
         and last['pim_instructions']==2*PIM_PER_TOKEN and last['decode_windows']==2,'incomplete 72B trace')
    need(inv['sample_layers']==80 and 0<inv['kept_records']<last['total_instructions']
         and inv['cpu_instructions']+inv['pim_instructions']==last['total_instructions'],'selection/inventory mismatch')
    need(workload['passed'] and workload['prompt_tokens']==55 and workload['completed_decode_tokens']==2
         and workload['decode_input_token_ids']==[32,4108] and workload['prefill_in_trace'] is False,'wrong decode workload')
    run.update(status='capture_complete',end=now(),archive=stream,selected_records=inv['kept_records'],
        total_records=last['total_instructions'],pim_per_token=PIM_PER_TOKEN,gemv_per_token=len(SHAPES),
        metadata_sha256={n:sha(DATA/n) for n in ('markers.jsonl','inventory.json','workload.json','routing.json')})
    save(DATA/'capture.json',run)
    save(DATA/'state.json',run)


def emit():
    # systemd-run --pipe carries compressed bytes to the Windows receiver.
    cg=limits(STREAM,4)
    save(ROOT/'stream-ready.json',dict(time=now(),invocation=os.environ.get('INVOCATION_ID')))
    digest=hashlib.sha256()
    size=0
    with FIFO.open('rb',buffering=0) as source, (DATA/'compress.log').open('xb') as err:
        proc=subprocess.Popen(['/usr/bin/zstd','-q','-5','--long=25','-T1','-c'],stdin=source,stdout=subprocess.PIPE,stderr=err)
        try:
            tick=0
            while block:=proc.stdout.read(256<<10):
                need(size+len(block)<=MAX_ARCHIVE,'selected trace cap of 16 GiB reached')
                sys.stdout.buffer.write(block)
                digest.update(block)
                size+=len(block)
                if time.monotonic()>=tick:
                    resource_check(cg)
                    save(DATA/'stream-state.json',dict(status='compressing',bytes=size,time=now()))
                    tick=time.monotonic()+5
            sys.stdout.buffer.flush()
            need(proc.wait()==0 and size>0,'selected compressor failed or produced no data')
        finally:
            proc.stdout.close()
            if proc.poll() is None: proc.terminate();proc.wait()
    save(DATA/'stream.json',dict(bytes=size,sha256=digest.hexdigest(),end=now(),storage='stream_to_windows'))


if __name__=='__main__':
    mode=sys.argv[1]
    try:
        if mode=='start': start()
        elif mode=='stream':
            cmd=unit_args(STREAM,4,'emit')
            os.execv('/usr/bin/systemd-run',[cmd[0],'--wait','--pipe','--quiet',*cmd[1:]])
        elif mode=='capture':capture()
        elif mode=='emit':emit()
        else:raise ValueError('unknown action')
    except Exception:
        if mode in ('emit','capture'):
            save(ROOT/('stream-failure.json' if mode=='emit' else 'capture-failure.json'),
                 dict(time=now(),traceback=traceback.format_exc()))
            if mode=='capture':
                subprocess.run(['systemctl','--user','stop',STREAM+'.service'],check=False)
        raise
