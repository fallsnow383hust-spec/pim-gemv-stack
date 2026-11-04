"""One system service, sequential baseline jobs, no server trace files."""
import hashlib,hmac,json,os,resource,signal,socket,struct,subprocess,threading,time,traceback,zlib
from pathlib import Path
from validate_case import validate
ROOT=Path(__file__).resolve().parent
END=1793784720.0 # 2026-11-04 09:32:00 UTC; never reset
PORT=17736
GIB=1<<30
STOP=threading.Event()
ACTIVE=None
LOCK=threading.Lock()
def save(p,x):
    temp=p.with_suffix(p.suffix+'.tmp');temp.write_text(json.dumps(x,indent=2)+'\n');temp.replace(p)
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def ident(pid):
    d=Path('/proc')/str(pid)
    return dict(pid=pid,start_ticks=int((d/'stat').read_text().rsplit(')',1)[1].split()[19]),command=(d/'cmdline').read_bytes().replace(b'\0',b' ').decode(),pgid=os.getpgid(pid),sid=os.getsid(pid),affinity=sorted(os.sched_getaffinity(pid)),cgroup=(d/'cgroup').read_text())
def recv(f,n):
    b=bytearray()
    while len(b)<n:
        x=f.read(n-len(b))
        if not x:raise EOFError('sender closed before frame completion')
        b.extend(x)
    return bytes(b)
def resource_sample():
    cg=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
    assert cg.name=='pim-qwen32b-replay-20261104.service' and 'system.slice' in str(cg)
    assert (cg/'memory.high').read_text().strip()==(cg/'memory.max').read_text().strip()=='max'
    swap=int((cg/'memory.swap.current').read_text());assert (cg/'memory.swap.max').read_text().strip()=='0'
    available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
    rss=0;processes=[]
    for pid in (cg/'cgroup.procs').read_text().split():
        try:
            st=Path('/proc',pid,'status').read_text();v={x.split(':')[0]:int(x.split()[1])*1024 for x in st.splitlines() if x.startswith(('VmRSS:','VmSwap:'))}
            rss+=v.get('VmRSS',0);swap+=v.get('VmSwap',0);processes.append(int(pid))
        except (FileNotFoundError,ProcessLookupError):pass
    stat=os.statvfs(ROOT);free=stat.f_bavail*stat.f_frsize
    row=dict(at=time.time(),available=available,rss=rss,swap=swap,cgroup_current=int((cg/'memory.current').read_text()),disk_free=free,pids=processes,active=ACTIVE)
    with LOCK:
        with (ROOT/'resources.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
        save(ROOT/'resources-current.json',row)
    if time.time()>=END or available<32*GIB or swap or free<32*GIB:raise RuntimeError('deadline/host-available/swap/disk guard: '+json.dumps(row))
    return row
def guard():
    try:
        while not STOP.wait(1):resource_sample()
    except BaseException:
        save(ROOT/'guard-failure.json',dict(at=time.time(),error=traceback.format_exc()));STOP.set()
def run_job(conn,job,settings):
    global ACTIVE
    name=job['name'];d=ROOT/'runs'/name;d.mkdir(parents=True,exist_ok=False);ACTIVE=name
    save(d/'job.json',job);save(d/'config.json',settings['config'])
    (d/'bands.txt').write_text(''.join(' '.join(str(b[k]) for k in ('begin','end','base','ldm','m','k','id'))+'\n' for b in job['bands']))
    env=dict(os.environ,REPLAY_OBSERVE='1',REPLAY_BANDS=str(d/'bands.txt'),PREF_ROI=str(job['begin']-job['warmup_begin']),PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    started=time.monotonic();fd=os.memfd_create('qwen32b-replay');os.fchmod(fd,0o700)
    with (ROOT/'experiment').open('rb') as f:
        while b:=f.read(1024*1024):os.write(fd,b)
    sim=None;identity=None;errors=[];transport={};t=None
    result=dict(status='failed',job=job,started_utc=time.time(),simulator_sha256=sha(ROOT/'experiment'),config_sha256=sha(d/'config.json'),mmu_sha256=settings['mmu_sha256'])
    try:
        resource_sample()
        with (d/'sim.log').open('xb') as log:
            sim=subprocess.Popen(['taskset','-c','6',f'/proc/self/fd/{fd}',str(d/'config.json'),settings['mmu'],'-',str(d/'output.json')],cwd=d,env=env,stdin=subprocess.PIPE,stdout=log,stderr=log,pass_fds=(fd,),start_new_session=True)
            for _ in range(100):
                identity=ident(sim.pid)
                if identity['affinity']==[6] and not identity['command'].startswith('taskset'):break
                time.sleep(.01)
            assert identity['affinity']==[6];save(d/'launch.json',identity)
            save(ROOT/'active.json',dict(status='running',job=name,started=result['started_utc'],simulator=identity))
            conn.sendall(b'READY\n')
            def feed():
                try:
                    h=hashlib.sha256();total=0;z=zlib.decompressobj();wire=0
                    f=conn.makefile('rb',buffering=64*1024)
                    while True:
                        n=struct.unpack('!I',recv(f,4))[0]
                        if not n:break
                        assert n<=1024*1024
                        data=recv(f,n);wire+=n
                        while data:
                            b=z.decompress(data,1024*1024);data=z.unconsumed_tail
                            if b:h.update(b);total+=len(b);sim.stdin.write(b)
                    assert z.eof and not z.unused_data
                    n=struct.unpack('!I',recv(f,4))[0];assert n<65536
                    trailer=json.loads(recv(f,n));assert trailer['plain_bytes']==total and trailer['normalized_plain_sha256']==h.hexdigest()
                    assert trailer['emitted']==job['end']-job['warmup_begin']+int(job['end']<settings['plan']['source_total'])
                    assert trailer['counts']['measured_pim']==job['expected_pim']
                    sim.stdin.close();transport.update(trailer,status='complete',wire_bytes=wire)
                    save(d/'producer.json',transport)
                except BaseException:errors.append(traceback.format_exc())
            t=threading.Thread(target=feed,daemon=True);t.start()
            while sim.poll() is None:
                if errors or STOP.is_set():raise RuntimeError('feed/guard failed: '+str(errors))
                time.sleep(.5)
            t.join(10);assert not t.is_alive() and not errors and sim.returncode==0,(sim.returncode,errors)
        assert transport.get('status')=='complete'
        output=read(d/'output.json');metrics=validate(output,settings,job,'baseline');obs=read(d/'observer.json')
        assert obs['retired_pim']==job['expected_pim']==obs['critical'].get('instructions',0)
        assert obs['walk_rows']*128==(d/'walk-events.bin').stat().st_size
        save(d/'metrics.json',metrics)
        hashes={n:sha(d/n) for n in ['job.json','config.json','producer.json','output.json','observer.json','walk-events.bin','metrics.json','launch.json']}
        save(d/'sha256.json',hashes)
        result.update(status='validated',metrics=metrics,hashes=hashes)
        conn.sendall((json.dumps(dict(status='validated',job=name,seconds=time.monotonic()-started))+'\n').encode())
    except BaseException as exc:
        result['error']=repr(exc);result['traceback']=traceback.format_exc();STOP.set()
        try:conn.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        if sim is not None and sim.poll() is None and ident(sim.pid)['start_ticks']==identity['start_ticks']:
            os.killpg(sim.pid,signal.SIGTERM)
            try:sim.wait(timeout=10)
            except subprocess.TimeoutExpired:os.killpg(sim.pid,signal.SIGKILL);sim.wait()
        if t:t.join(5)
        raise
    finally:
        os.close(fd);result.update(seconds=time.monotonic()-started,simulator_returncode=None if sim is None else sim.poll(),ended_utc=time.time())
        save(d/'result.json',result);ACTIVE=None
        save(ROOT/'active.json',dict(status=result['status'],last_job=name,ended=result['ended_utc']))
def main():
    assert time.time()<END
    assert read(ROOT/'gate-verification.json')['status']=='passed'
    with (ROOT/'controller.once').open('x') as f:f.write(str(time.time()))
    settings=read(ROOT/'settings.json');jobs={x['name']:x for x in read(ROOT/'jobs.json')}
    assert sha(Path(settings['mmu']))==settings['mmu_sha256']
    build=read(ROOT/'build.json');assert sha(ROOT/'experiment')==build['experiment']
    key=(ROOT/'replay-session.key').read_bytes();assert len(key)==32
    resource_sample();threading.Thread(target=guard,daemon=True).start()
    server=socket.socket();server.bind(('127.0.0.1',PORT));server.listen(1);server.settimeout(1)
    save(ROOT/'listener.json',dict(port=PORT,controller=ident(os.getpid()),deadline=END,at=time.time()))
    completed=[]
    try:
        while len(completed)<len(jobs) and not STOP.is_set():
            try:conn,_=server.accept()
            except socket.timeout:continue
            with conn:
                conn.settimeout(60)
                raw=b''
                while not raw.endswith(b'\n'):
                    byte=conn.recv(1)
                    if not byte:raise EOFError('connection closed before authenticated request')
                    raw+=byte;assert len(raw)<2048
                req=json.loads(raw);assert hmac.compare_digest(req['token'],key.hex())
                if req.get('job')=='transport-gate':
                    conn.sendall(b'READY\n');f=conn.makefile('rb');n=struct.unpack('!I',recv(f,4))[0];assert n<=1024*1024
                    blob=zlib.decompress(recv(f,n));assert len(blob)==512*1024
                    receipt=dict(status='passed',bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),at=time.time())
                    save(ROOT/'transport-gate.json',receipt);conn.sendall((json.dumps(receipt)+'\n').encode());continue
                name=req['job'];assert name in jobs and name not in completed
                conn.settimeout(None);run_job(conn,jobs[name],settings);completed.append(name)
                save(ROOT/'completed.json',dict(jobs=completed,total=len(jobs),at=time.time()))
        assert len(completed)==len(jobs),'not all jobs completed'
        save(ROOT/'result.json',dict(status='complete',jobs=completed,at=time.time()))
    finally:server.close();STOP.set()
if __name__=='__main__':
    resource.setrlimit(resource.RLIMIT_AS,(128*GIB,128*GIB));resource.setrlimit(resource.RLIMIT_CORE,(0,0));os.sched_setaffinity(0,{2})
    try:main()
    except BaseException:save(ROOT/'failure.json',dict(at=time.time(),error=traceback.format_exc()));raise
