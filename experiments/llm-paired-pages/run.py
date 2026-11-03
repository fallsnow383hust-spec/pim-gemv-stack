"""Four host lanes. Each simulation retains a single modeled core and a fixed input."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import traceback

from check import read, sha, verify

ROOT=Path(__file__).resolve().parent
MIB=1<<20
GIB=1<<30
SPECS=read(ROOT/'specs.json')
CG=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
STOP=threading.Event()
LOCK=threading.Lock()
PEAK=dict(peak_rss=0,peak_tmpfs=0,peak_cgroup=0,min_host_available=2**63,samples=0)


def save(p,obj):
    tmp=p.with_suffix('.writing')
    tmp.write_text(json.dumps(obj,separators=(',',':'))+'\n')
    tmp.replace(p)


def snapshot():
    with LOCK:
        pids=[int(x) for x in (CG/'cgroup.procs').read_text().split()]
        rss=0
        for pid in pids:
            try:status=Path(f'/proc/{pid}/status').read_text().splitlines()
            except (FileNotFoundError,ProcessLookupError):continue
            for line in status:
                if line.startswith('VmRSS:'):rss+=int(line.split()[1])*1024
                if line.startswith('VmSwap:'):assert int(line.split()[1])==0
        ram=0
        for d,_,names in os.walk(ROOT):
            for name in names:
                try:ram+=(Path(d)/name).stat().st_size
                except FileNotFoundError:pass
        available=int(next(x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')).split()[1])*1024
        service=int((CG/'memory.current').read_text())
        assert (CG/'memory.swap.max').read_text().strip()==(CG/'memory.swap.current').read_text().strip()=='0'
        assert available>=32*GIB and rss+ram<8*GIB and ram<512*MIB, (available,rss,ram)
        PEAK.update(peak_rss=max(PEAK['peak_rss'],rss),peak_tmpfs=max(PEAK['peak_tmpfs'],ram),
                    peak_cgroup=max(PEAK['peak_cgroup'],service),min_host_available=min(PEAK['min_host_available'],available),
                    samples=PEAK['samples']+1)
        with (ROOT/'resources.jsonl').open('a') as f:
            f.write(json.dumps(dict(utc=time.time(),rss=rss,ram=ram,available=available,cgroup=service,swap=0,pids=pids))+'\n')
        return time.time()


def identity(p,core):
    proc=Path('/proc')/str(p.pid)
    deadline=time.monotonic()+3
    while os.sched_getaffinity(p.pid)!={core} and time.monotonic()<deadline:time.sleep(.01)
    assert os.sched_getaffinity(p.pid)=={core}
    return dict(pid=p.pid,start_ticks=int((proc/'stat').read_text().rsplit(')',1)[1].split()[19]),
                command=(proc/'cmdline').read_bytes().replace(b'\0',b' ').decode(),affinity=[core],
                pgid=os.getpgid(p.pid),sid=os.getsid(p.pid))


def execute(model,unit,page,mode,simcpu,prodcpu,gate=None):
    pair=f'{model}-{unit}-{page}' if not gate else 'gate-'+page
    case=ROOT/pair/mode
    case.mkdir(parents=True,exist_ok=False)
    job=gate['job'] if gate else read(ROOT/f'{model}-{unit}-job.json')
    settings=read(ROOT/(model+'-settings.json'))
    plan=read(ROOT/(model+'-layout.json')); spec=SPECS[model][unit]
    env=dict(os.environ,PAIR_WARM=str(job['begin']-job['warmup_begin']),PAIR_PAGES=page,PAIR_MODE=mode,
             PAIR_PROD_CPU=str(prodcpu),PAIR_PRODUCER_RESULT=str(case/'producer.json'),PAIR_LAYOUT=str(ROOT/(model+'-layout.json')),
             PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    assert sha(Path(settings['mmu']))==spec['mmu_sha256']
    if gate:producer=['cat',str(gate['file'])]
    elif unit=='full':
        producer=['python3','-B',str(ROOT/'stream_native.py'),str(ROOT/(model+'-settings.json')),str(ROOT/f'{model}-{unit}-job.json')]
    else:producer=['gzip','-dc',str(ROOT/SPECS[model]['archive']['file'])]
    assert not STOP.is_set()
    fd=os.memfd_create('paired-pim-simulator')
    with (ROOT/'experiment').open('rb') as f,os.fdopen(os.dup(fd),'wb') as dest:shutil.copyfileobj(f,dest)
    os.fchmod(fd,0o700)
    started=time.monotonic();pro=sim=None
    try:
        with (case/'sim.log').open('xb') as log,(case/'input.log').open('xb') as src:
            pro=subprocess.Popen(['taskset','-c',str(prodcpu),*producer],env=env,stdout=subprocess.PIPE,stderr=src,start_new_session=True)
            sim=subprocess.Popen(['taskset','-c',str(simcpu),f'/proc/self/fd/{fd}',str(ROOT/f'{model}-{unit}-config.json'),settings['mmu'],'-',str(case/'output.json')],
                                 cwd=case,env=env,stdin=pro.stdout,stdout=log,stderr=log,pass_fds=(fd,),start_new_session=True)
            pro.stdout.close()
            save(case/'launch.json',dict(utc=time.time(),sim=identity(sim,simcpu),producer=identity(pro,prodcpu),pair=pair,mode=mode))
            while sim.poll() is None or pro.poll() is None:
                if sim.poll() not in (0,None) or pro.poll() not in (0,None):
                    raise RuntimeError(f'{pair}/{mode}: child failed {sim.poll()}/{pro.poll()}: '+(case/'sim.log').read_text()[-600:])
                if STOP.is_set() or time.monotonic()-started>12*3600:raise RuntimeError('guard or case wall limit')
                time.sleep(1 if gate else 5)
            assert sim.returncode==pro.returncode==0
        if unit=='full' and not gate:
            receipt=read(case/'producer.json')
            assert receipt['normalized_plain_sha256']==spec['normalized_sha256'] and receipt['counts']==spec['inputs']
        row=verify(case,model,mode,page,plan,job,spec,gate=bool(gate))
        if mode=='resident':
            base=read(case.parent/'baseline/accepted.json')
            assert row['physical_order']==base['physical_order'] and row['layout']==base['layout']
        row.update(seconds=time.monotonic()-started,case=pair+'/'+mode,utc=time.time(),counters_guard=dict(PEAK),
                   binary_sha256=read(ROOT/'build.json')['experiment'],input_sha256=sha(gate['file']) if gate else spec['normalized_sha256'] if unit=='full' else SPECS[model]['archive']['sha256'])
        save(case/'accepted.json',row)
    finally:
        for child in (sim,pro):
            if child is not None and child.poll() is None:child.kill();child.wait()
        os.close(fd)


def smoke():
    model='smollm17'; source=ROOT/SPECS[model]['archive']['file']; count=16384;warm=32;pim=0
    assert sha(source)==SPECS[model]['archive']['sha256']
    dest=ROOT/'gate.jsonl'
    with gzip.open(source,'rb') as src,dest.open('xb') as out:
        h=json.loads(next(src));h.update(host_instruction_limit=count,measurement_begin_event_seq=warm,scope='format and leaf-size gate')
        out.write(json.dumps(h).encode()+b'\n');out.write(next(src))
        for i in range(count+1):
            line=next(src);out.write(line)
            pim+=warm<=i<count and b'"event":"PIM_OP"' in line
    assert pim>0
    gate=dict(file=dest,job=dict(unit='gate',begin=warm,end=count,warmup_begin=0,expected_pim=pim))
    for page in ('4k','2m'):
        for mode in ('baseline','resident'):execute(model,'layer5',page,mode,10,11,gate)
    a,b=[read(ROOT/('gate-'+p)/'baseline/accepted.json') for p in ('4k','2m')]
    assert a['data_and_table_sha256']==b['data_and_table_sha256'] and a['physical_order']==b['physical_order'] and a['witness']['actual']>b['witness']['actual']
    obs=read(ROOT/'gate-2m/baseline/observer.json')
    assert any(row['hist']['delta_2m_between_large_leaves'] for row in obs['strides'])
    save(ROOT/'gate-passed.json',dict(data_sha256=a['data_and_table_sha256'],walks_4k=a['witness']['actual'],walks_2m=b['witness']['actual'],measured_pim=pim,
         gate_input_sha256=sha(dest),originals_retained=True))


def guard():
    try:
        while not STOP.is_set():
            snapshot();STOP.wait(4)
    except Exception:
        save(ROOT/'guard-failure.json',dict(error=traceback.format_exc(),peak=PEAK));STOP.set()


def lane(cases,sim,producer):
    for model,unit,page in cases:
        for mode in ('baseline','resident'):execute(model,unit,page,mode,sim,producer)


def main():
    assert os.sched_getaffinity(0)==set(range(8,16))
    for name,digest in read(ROOT/'inputs.json').items():assert sha(ROOT/name)==digest
    assert sha(ROOT/'experiment')==read(ROOT/'build.json')['experiment']
    for model in SPECS:assert sha(ROOT/SPECS[model]['archive']['file'])==SPECS[model]['archive']['sha256']
    snapshot()
    observer=threading.Thread(target=guard,daemon=True);observer.start()
    try:
        smoke()
        lanes=[([('qwen7b','full','4k')],8,9),([('smollm17','full','2m')],10,11),
               ([('qwen7b','layer5','2m'),('qwen7b','full','2m')],12,13),
               ([('smollm17','layer5','2m'),('smollm17','full','4k')],14,15)]
        failures=[]
        with ThreadPoolExecutor(max_workers=4) as pool:
            work={pool.submit(lane,*args):args for args in lanes}
            for task in as_completed(work):
                try:task.result()
                except Exception:
                    failures.append(dict(lane=work[task],error=traceback.format_exc()))
                    save(ROOT/'lane-failures.json',failures)
        if failures:raise RuntimeError('one or more lanes failed')
        save(ROOT/'complete.json',dict(cases=12,peak=PEAK,utc=time.time()))
    except Exception:
        save(ROOT/'failure.json',dict(error=traceback.format_exc(),peak=PEAK));raise
    finally:
        STOP.set();observer.join()


if __name__=='__main__':main()
