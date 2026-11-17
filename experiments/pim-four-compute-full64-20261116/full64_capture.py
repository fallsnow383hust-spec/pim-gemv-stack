"""Capture both Qwen32B decode tokens without filtering; keep the compressed bytes in private tmpfs."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

ROOT = Path('/tmp/pim-qwen32b-full64-20261117')
DATA = ROOT / 'capture'
FIFO = DATA / 'native.fifo'
CAPTURE = 'pim-qwen32b-full64-capture-20261117'
STREAM = 'pim-qwen32b-full64-stream-20261117'
GIB = 2**30
RESERVE = 16 * GIB
ADMISSION = 33 * GIB


def at():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def load(path):
    return json.loads(path.read_bytes())


def save(path, data):
    draft = path.with_name(path.name + '.writing')
    draft.write_text(json.dumps(data, indent=2) + '\n')
    draft.replace(path)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def need(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def available():
    line = next(x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))
    return int(line.split()[1]) * 1024


def envelope(name, core):
    need(Path.cwd() == ROOT and ROOT.stat().st_uid == os.getuid(), 'unexpected workspace')
    need(subprocess.check_output(['findmnt', '-no', 'FSTYPE', '-T', str(ROOT)], text=True).strip() == 'tmpfs',
         'capture workspace must be tmpfs')
    cg = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
    need(cg.name == name + '.service' and (cg/'memory.max').read_text().strip() == str(20*GIB)
         and (cg/'memory.swap.max').read_text().strip() == '0' and os.sched_getaffinity(0) == {core},
         'cgroup or core mismatch')
    os.environ.update(TMPDIR=str(DATA), TMP=str(DATA), TEMP=str(DATA), OMP_NUM_THREADS='1',
                      OPENBLAS_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
    return cg


def record_resources(cg, record):
    free = available()
    record['min_host_available'] = min(record.get('min_host_available', free), free)
    record['max_swap'] = max(record.get('max_swap', 0), int((cg/'memory.swap.current').read_text()))
    need(free >= RESERVE and not record['max_swap'], 'host memory reserve or task swap reached')
    return free


def start_unit(name, core, entry, *arguments):
    subprocess.run(['systemd-run', '--user', '--unit='+name, '-p', 'CPUQuota=100%', '-p',
        'MemoryMax='+str(20*GIB), '-p', 'MemorySwapMax=0', '-p', 'LimitCORE=0', '-p',
        'LimitAS='+str(128*GIB), '-p', 'UMask=0077', '-p', 'Nice=10', '-p', 'WorkingDirectory='+str(ROOT),
        '/usr/bin/taskset', '-c', str(core), '/usr/bin/python3', '-B', str(entry), *arguments], check=True)


def stop_own_process(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def spool():
    cg = envelope(STREAM, 4)
    part = DATA / 'native.jsonl.zst.partial'
    record = dict(start=at(), compressor='zstd -5 --long=25 -T1', core=4, reserve=RESERVE)
    save(DATA/'spool-state.json', dict(record, status='opening_fifo'))
    content_hash = hashlib.sha256()
    size = 0
    with part.open('xb') as output, FIFO.open('rb', buffering=0) as feed:
        with (DATA/'zstd.log').open('xb') as err:
            proc = subprocess.Popen(['/usr/bin/zstd','-q','--long=25','-5','-T1','-c'],
                                    stdin=feed, stdout=subprocess.PIPE, stderr=err)
            try:
                tick = 0
                while block := proc.stdout.read(2**18):
                    output.write(block)
                    content_hash.update(block)
                    size += len(block)
                    if time.monotonic() >= tick:
                        free = record_resources(cg, record)
                        need(shutil.disk_usage(ROOT).free > GIB, 'private tmpfs low on space')
                        save(DATA/'spool-state.json', dict(record, status='compressing', bytes=size,
                                                           time=at(), available=free))
                        tick = time.monotonic()+5
                need(proc.wait() == 0 and size > 0, 'incomplete compressor output')
                record_resources(cg, record)
            finally:
                proc.stdout.close()
                stop_own_process(proc)
    need(not (DATA/'native.jsonl.zst').exists(), 'compressed capture already published')
    part.rename(DATA/'native.jsonl.zst')
    save(DATA/'spool.json', dict(record, end=at(), bytes=size, sha256=content_hash.hexdigest()))


def capture():
    cg = envelope(CAPTURE, 2)
    need(not DATA.exists(), 'existing capture must be inspected before starting')
    need(available() >= ADMISSION, 'insufficient memory for initialization')
    plan = load(ROOT/'capture-plan.json')['capture']
    argv = list(plan['capture_argv'])
    need(argv[argv.index('-sample_layers')+1]=='0', 'collector must preserve all instructions')
    tool = Path(argv[argv.index('-t')+1])
    binary = Path(argv[argv.index('--')+1])
    model = Path(argv[argv.index('--model')+1])
    model_id = model.stat()
    need(model_id.st_ino == 17200158 and model_id.st_size == 65535969216
         and model_id.st_mtime_ns == 1793669308352422064, 'accepted GGUF identity changed')
    need(sha(tool) == plan['pintool_sha256'] and sha(binary) == plan['capture_binary_sha256'],
         'capture program or Pin tool changed')
    need(sha(Path(argv[0])) == 'ad8d05780cbd77bd1fee2503c6797c78193a79f37f5dd6ec386804c5fffec323'
         and sha(Path(argv[argv.index('--prompt-token-ids')+1])) == 'ec1d7535fd97ae214bbc43bcefaded707f26fd1dafe0a2d642650a81ad90f5b4'
         and sha(Path(argv[argv.index('--teacher-forcing-file')+1])) == 'ae256905fa54537d795e24602e4cec9a50034d35acaf29a078dd49fa249ad06f',
         'Pin, prompt or decode tokens changed')
    DATA.mkdir(mode=0o700)
    os.mkfifo(FIFO, 0o600)
    for flag, target in [('-o', FIFO), ('-marker_output', DATA/'markers.jsonl'),
                         ('-inventory_output', DATA/'inventory.json'), ('--output', DATA/'workload.json'),
                         ('--routing-output', DATA/'routing.json')]:
        argv[argv.index(flag)+1] = str(target)
    env = {**os.environ, **plan['capture_env']}
    for key in plan['unset_env']:
        env.pop(key, None)
    record = dict(start=at(), core=2, sample_layers=0, argv=argv, model_identity=[
        model_id.st_dev,model_id.st_ino,model_id.st_size,model_id.st_mtime_ns], reserve=RESERVE,
        memory_max=20*GIB, swap_max=0, invocation=os.environ.get('INVOCATION_ID'))
    save(DATA/'launch.json',record)
    start_unit(STREAM, 4, Path(__file__).resolve(), 'spool')
    try:
        with (DATA/'pin.log').open('xb') as log:
            proc = subprocess.Popen(argv, cwd=DATA, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                record.update(pid=proc.pid,start_ticks=int(Path(f'/proc/{proc.pid}/stat').read_text().rsplit(')',1)[-1].split()[19]))
                while proc.poll() is None:
                    free = record_resources(cg, record)
                    need(not (ROOT/'spool-failure.json').exists(), 'compression service failed')
                    save(DATA/'state.json', dict(record,status='capturing',available=free,time=at()))
                    time.sleep(3)
                need(proc.returncode==0, 'Pin exited '+str(proc.returncode))
            finally:
                stop_own_process(proc)
        for _ in range(120):
            if (DATA/'spool.json').is_file():break
            need(not (ROOT/'spool-failure.json').exists(), 'compression failed at EOF')
            time.sleep(1)
        spool_info=load(DATA/'spool.json')
        inv=load(DATA/'inventory.json')
        markers=[json.loads(line) for line in (DATA/'markers.jsonl').read_bytes().splitlines()]
        final=markers[-1]
        need(final['event']=='TRACE_SUMMARY' and not final['core_migrations']
             and final['pim_instructions']==62469120 and inv['sample_layers']==0 and inv['lookahead_records']==0
             and inv['kept_records']==final['total_instructions']==inv['cpu_instructions']+inv['pim_instructions']
             and sum(row['event']=='PIM_GEMV_BEGIN' for row in markers)==898, 'incomplete 64-layer capture')
        need((DATA/'native.jsonl.zst').stat().st_size==spool_info['bytes'], 'compressed size changed')
        record.update(status='capture_complete',end=at(),compressed=spool_info,instructions=inv['kept_records'],
                      metadata_sha256={n:sha(DATA/n) for n in ('markers.jsonl','inventory.json','workload.json','routing.json')})
        save(DATA/'capture.json',record)
        save(DATA/'state.json',record)
    finally:
        if not (DATA/'spool.json').is_file():
            subprocess.run(['systemctl','--user','stop',STREAM+'.service'],check=False)


if __name__=='__main__':
    mode=sys.argv[1]
    try:
        if mode=='start':
            need(not (ROOT/'capture').exists(), 'capture already exists')
            start_unit(CAPTURE, 2, Path(__file__).resolve(), 'capture')
        elif mode=='capture':capture()
        elif mode=='spool':spool()
        else:raise ValueError('unsupported operation')
    except Exception:
        if mode in ('capture','spool'):
            save(ROOT/(mode+'-failure.json'),dict(time=at(),traceback=traceback.format_exc()))
        raise
