"""Small real-input observer on/off equivalence, never a 32B performance result."""
import gzip,hashlib,json,os,resource,signal,subprocess,time,sys
from pathlib import Path
from validate_case import validate
ROOT=Path(__file__).resolve().parent
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def identity(pid):
    d=Path('/proc')/str(pid)
    return dict(pid=pid,start_ticks=int((d/'stat').read_text().rsplit(')',1)[1].split()[19]),command=(d/'cmdline').read_bytes().replace(b'\0',b' ').decode(),pgid=os.getpgid(pid),sid=os.getsid(pid),affinity=sorted(os.sched_getaffinity(pid)),cgroup=(d/'cgroup').read_text())
def main():
    label=sys.argv[1] if len(sys.argv)>1 else 'gate'
    assert label in ('gate','gate-r2','gate-r3','gate-r4')
    spec=json.loads((ROOT/'gate.json').read_text());s=spec['settings'];j=spec['job']
    assert sha(ROOT/'gate.jsonl.gz')==spec['input_sha256']
    assert sha(Path(s['mmu']))==s['mmu_sha256']
    with (ROOT/(label+'.once')).open('x') as f:f.write(str(time.time()))
    results={};samples=[]
    for mode in ('stock','observed'):
        d=ROOT/(label+'-'+mode);d.mkdir(exist_ok=False)
        cfg=dict(s['config']);cfg['simulation']=dict(max_cycles=10000000,summary_only=False)
        save(d/'config.json',cfg)
        (d/'bands.txt').write_text(''.join(' '.join(str(b[k]) for k in ('begin','end','base','ldm','m','k','id'))+'\n' for b in j['bands']))
        env=dict(os.environ,REPLAY_BANDS=str(d/'bands.txt'),PREF_ROI=str(j['begin']-j['warmup_begin']),PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
        if mode=='observed':env['REPLAY_OBSERVE']='1'
        binary=ROOT/('stock' if mode=='stock' else 'experiment');fd=os.memfd_create('32b-observer-gate');os.write(fd,binary.read_bytes());os.fchmod(fd,0o700)
        started=time.monotonic()
        with (d/'sim.log').open('xb') as log:
            p=subprocess.Popen(['taskset','-c','6',f'/proc/self/fd/{fd}',str(d/'config.json'),s['mmu'],'-',str(d/'output.json')],cwd=d,env=env,stdin=subprocess.PIPE,stdout=log,stderr=log,pass_fds=(fd,),start_new_session=True)
            ident=identity(p.pid);save(d/'launch.json',ident)
            import threading
            errors=[]
            def send():
                try:
                    with gzip.open(ROOT/'gate.jsonl.gz','rb') as f:
                        while b:=f.read(1024*1024):p.stdin.write(b)
                    p.stdin.close()
                except BaseException as e:errors.append(repr(e))
            t=threading.Thread(target=send);t.start()
            try:
                while p.poll() is None:
                    avail=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
                    st=Path('/proc',str(p.pid),'status').read_text();sw=int(st.split('VmSwap:')[1].split()[0])*1024 if 'VmSwap:' in st else 0
                    samples.append(dict(mode=mode,at=time.time(),available=avail,swap=sw))
                    if avail<32*2**30 or sw or time.monotonic()-started>300 or __import__('replay_base').STOP.is_set():raise RuntimeError('gate host/time/swap guard')
                    time.sleep(.5)
                t.join(5);assert not t.is_alive() and not errors and p.returncode==0,(p.returncode,errors)
            except BaseException:
                if p.poll() is None and identity(p.pid)['start_ticks']==ident['start_ticks']:os.killpg(p.pid,signal.SIGTERM)
                p.wait(timeout=10);t.join(5);raise
            finally:os.close(fd)
        output=json.loads((d/'output.json').read_text());metrics=validate(output,s,j,'baseline')
        results[mode]=dict(seconds=time.monotonic()-started,metrics=metrics,output_sha256=sha(d/'output.json'))
        save(d/'result.json',results[mode])
    a=json.loads((ROOT/(label+'-stock/output.json')).read_text());b=json.loads((ROOT/(label+'-observed/output.json')).read_text())
    assert a==b,'observer changed original records or summary'
    obs=json.loads((ROOT/(label+'-observed/observer.json')).read_text())
    assert obs['retired_pim']==j['expected_pim']==obs['critical']['instructions']
    assert obs['walk_rows']*128==(ROOT/(label+'-observed/walk-events.bin')).stat().st_size
    save(ROOT/'gate-verification.json',dict(status='passed',results=results,all_original_output_equal=True,observer_measured_pim=obs['retired_pim'],real_slice_only=True,full32b_layout_gate=False,resources=samples))
    print(json.dumps(dict(status='passed',results=results)))
if __name__=='__main__':
    resource.setrlimit(resource.RLIMIT_AS,(128*2**30,128*2**30));resource.setrlimit(resource.RLIMIT_CORE,(0,0));os.sched_setaffinity(0,{2})
    try:main()
    except BaseException as e:save(ROOT/'gate-failure.json',dict(error=repr(e),at=time.time()));raise
