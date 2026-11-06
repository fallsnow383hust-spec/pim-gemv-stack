"""Windows streaming sender: existing checked chunks -> compressed pipe; no extra trace."""
import ctypes,gzip,hashlib,io,json,os,struct,subprocess,sys,time,zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'reports/qwen32b-replay-retry-20261106/session'
sys.path[:0]=[str(ROOT/'experiments/stage541-layer-sampling'),str(ROOT/'experiments/qwen32b-capture')]
from stream_native import Normalizer,make_header,SEQ
from receive_stream import ChunkReader
END=0.0 # loaded from the authenticated service receipt
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3']
SERVER='/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-retry-20261106-v1'
def save(p,x):
    t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8');t.replace(p)
def check_parts(settings):
    for p in settings['local_parts']:
        s=Path(p['path']).stat();assert s.st_size==p['size'] and s.st_mtime_ns==p['mtime_ns'],'accepted input changed'
def candidates(stream,warm,end):
    pending=b''
    while True:
        block=stream.read(4*1024*1024)
        if not block:break
        block=pending+block;pos=block.rfind(b'\n');assert pos>=0
        pending=block[pos+1:];block=block[:pos+1]
        at=block.rfind(b'"seq":');assert at>=0
        last=int(SEQ.match(block,at)[1])
        if last<warm:continue
        for raw in block.splitlines(keepends=True):
            if b'"event":"SAMPLE_SEGMENT"' in raw:continue
            m=SEQ.search(raw);assert m is not None
            seq=int(m[1])
            if seq<warm:continue
            if seq>end:return
            yield seq,raw
            if seq==end:return
    assert not pending,'partial input line'
def send(settings,job,token):
    name=job['name'];d=OUT/name;d.mkdir(exist_ok=False)
    check_parts(settings);assert time.time()<END
    start=time.monotonic();normal=Normalizer(settings['remap']);h=hashlib.sha256();z=zlib.compressobj(level=1)
    count=dict(warm_cpu=0,warm_pim=0,measured_cpu=0,measured_pim=0,lookahead=0);plain=wire=emitted=0
    p=None;result=dict(status='failed',job=name,started_utc=time.time())
    try:
        with (d/'ssh.stderr.log').open('xb') as err:
            p=subprocess.Popen(SSH+['-W','127.0.0.1:17740','pim-server'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,creationflags=subprocess.CREATE_NO_WINDOW)
            save(d/'ssh-launch.json',dict(pid=p.pid,command=SSH+['-W','127.0.0.1:17740','pim-server'],started_utc=time.time()))
            p.stdin.write((json.dumps(dict(job=name,token=token))+'\n').encode());p.stdin.flush();assert p.stdout.readline()==b'READY\n','service handshake not READY'
            save(OUT/'active.json',dict(status='streaming',job=name,sender_pid=os.getpid(),ssh_pid=p.pid,started_utc=result['started_utc']))
            def frame(b):
                nonlocal wire
                for offset in range(0,len(b),65536):
                    part=b[offset:offset+65536];p.stdin.write(struct.pack('!I',len(part))+part);wire+=len(part)
            def emit(b):
                nonlocal plain
                h.update(b);plain+=len(b);data=z.compress(b)
                if data:frame(data)
            emit((json.dumps(make_header(settings,job),separators=(',',':'))+'\n').encode())
            emit((json.dumps(settings['vm_map'],separators=(',',':'))+'\n').encode())
            paths=[Path(x['path']) for x in settings['local_parts']]
            pending=bytearray();warm=job['warmup_begin'];end=job['end']
            with gzip.GzipFile(fileobj=io.BufferedReader(ChunkReader(paths),buffer_size=1024*1024)) as f:
                for seq,raw in candidates(f,warm,end):
                    assert seq==warm+emitted,'missing/reordered window record'
                    pending.extend(normal.line(raw,seq,warm));emitted+=1
                    if seq==end:count['lookahead']+=1
                    else:count[('warm_' if seq<job['begin'] else 'measured_')+('pim' if b'"event":"PIM_OP"' in raw else 'cpu')]+=1
                    if len(pending)>=1024*1024:emit(bytes(pending));pending.clear()
                    if emitted%100000==0:
                        assert time.time()<END,'authorized final deadline'
                        save(OUT/'progress.json',dict(job=name,emitted=emitted,expected=end-warm+int(end<settings['plan']['source_total']),seconds=time.monotonic()-start,plain_bytes=plain,wire_bytes=wire,at=time.time()))
            if pending:emit(bytes(pending))
            frame(z.flush());p.stdin.write(struct.pack('!I',0))
            assert emitted==end-warm+int(end<settings['plan']['source_total'])
            assert count['measured_cpu']+count['measured_pim']==end-job['begin'] and count['measured_pim']==job['expected_pim']
            trailer=dict(normalized_plain_sha256=h.hexdigest(),plain_bytes=plain,emitted=emitted,counts=count,sender_seconds=time.monotonic()-start)
            raw=json.dumps(trailer,separators=(',',':')).encode();p.stdin.write(struct.pack('!I',len(raw))+raw);p.stdin.flush()
            receipt=json.loads(p.stdout.readline());assert receipt['status']=='validated' and receipt['job']==name
            p.stdin.close();p.wait(timeout=30);assert p.returncode==0
            check_parts(settings);result.update(status='validated',transport=trailer,server=receipt)
    except BaseException as exc:
        result['error']=repr(exc)
        if p is not None and p.poll() is None:p.terminate();p.wait(timeout=15)
        raise
    finally:
        result.update(seconds=time.monotonic()-start,ended_utc=time.time(),ssh_returncode=None if p is None else p.poll());save(d/'sender-result.json',result)
def main():
    global END
    from continuation_contract import sender_deadline
    END=sender_deadline(OUT)
    if os.name=='nt':
        k=ctypes.windll.kernel32;k.GetCurrentProcess.restype=ctypes.c_void_p
        k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
        assert k.SetProcessAffinityMask(k.GetCurrentProcess(),1<<2)
    with (OUT/'sender.once').open('x') as f:f.write(str(time.time()))
    settings=json.loads((OUT/'settings.json').read_text());jobs=json.loads((OUT/'jobs.json').read_text());token=(OUT/'replay-session.key').read_bytes().hex()
    # First full sampled layer establishes observed throughput. All jobs remain frozen.
    jobs.sort(key=lambda j:(0 if j['name']=='layer-001-warm1' else 1,j['warmup_layers'],j['begin']))
    complete=[]
    for job in jobs:
        send(settings,job,token);complete.append(job['name']);save(OUT/'completed.json',dict(jobs=complete,total=len(jobs),at=time.time()))
    save(OUT/'result.json',dict(status='complete',jobs=complete,at=time.time()))
if __name__=='__main__':
    try:main()
    except BaseException as e:save(OUT/'sender-failure.json',dict(error=repr(e),at=time.time()));raise
