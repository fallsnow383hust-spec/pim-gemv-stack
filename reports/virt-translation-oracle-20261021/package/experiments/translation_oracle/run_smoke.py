#!/usr/bin/env python3
"""Bounded existing-Oracle wiring test, NOT an LLM performance experiment."""
import argparse,hashlib,json,os,resource,shutil,signal,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SNIPER=ROOT/'simulator/sniper'
def save(path,obj):path.write_text(json.dumps(obj,indent=2)+'\n')
def digest(path):
    if path.stat().st_size>32*1024**2:raise RuntimeError('large-input hash prohibited')
    return hashlib.sha256(path.read_bytes()).hexdigest()
def stats(path):
    d={}
    for l in path.read_text().splitlines():
        k,sep,v=l.partition('=')
        if sep:
            try:d[k.strip()]=float(v.split(',')[0])
            except ValueError:pass
    return d
def limits():
    os.sched_setaffinity(0,{4})
    resource.setrlimit(resource.RLIMIT_AS,(12*1024**3,12*1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE,(256*1024**2,256*1024**2))
def main(out):
    if shutil.disk_usage(ROOT).free<64*1024**3:raise RuntimeError('64 GiB disk reserve')
    trace=ROOT/'experiments/cpu_prefetch/data/four-streams.champsim.gz'
    if not trace.is_file():raise RuntimeError('existing synthetic 4-byte trace required')
    out.mkdir(parents=True,exist_ok=False)
    git=lambda *a:subprocess.check_output(['git',*a],cwd=ROOT,text=True).strip()
    save(out/'manifest.json',{'source_commit':git('rev-parse','HEAD'),'preexisting_status':git('status','--short'),
        'trace':str(trace.relative_to(ROOT)),'trace_bytes':trace.stat().st_size,'trace_sha256':digest(trace),
        'scope':'synthetic diagnostic; no LLM, no warmup, approximate 50k instruction hook; instruction+data Oracle',
        'configuration':'Meteor Lake P-core reference + DDR4-2400 x4; not actual Xeon',
        'binary_stat':{'bytes':(SNIPER/'lib/sniper').stat().st_size,'mtime_ns':(SNIPER/'lib/sniper').stat().st_mtime_ns},
        'source_hashes':{str(f.relative_to(ROOT)):digest(f) for f in (SNIPER/'config/translation_oracle').glob('*.cfg')}})
    rows=[]
    for case in ['baseline','stlb_hit','l1_hit']:
        d=out/case;d.mkdir()
        cmd=[str(SNIPER/'run-sniper'),'--no-cache-warming','--genstats','-s','stop-by-icount:50000',
             '-c',str(SNIPER/'config/translation_oracle'/f'{case}.cfg'),'-d',str(d),'--traces='+str(trace)]
        start=time.monotonic()
        with (d/'run.log').open('w') as f:
            proc=subprocess.Popen(cmd,cwd=SNIPER,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,preexec_fn=limits)
            try:code=proc.wait(timeout=180)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGTERM)
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                code=-1
        path=d/'simulation/sim.stats'
        if not path.exists():path=d/'sim.stats'
        values=stats(path) if path.exists() else {}
        save(d/'selected-stats.json',{k:v for k,v in values.items() if any(w in k for w in ['mmu','tlb','instruction_count','cycle_count','core.instructions','two_mb'])})
        inst=values.get('performance_model.instruction_count',0)
        row={'case':case,'returncode':code,'host_seconds':time.monotonic()-start,'instructions':inst,
             'frontend_instructions':values.get('core.instructions',0),'cycles':values.get('performance_model.cycle_count',0),
             'scope':'wiring smoke only; mapping equivalence and LLM ROI not validated'}
        row['window_passed']=code==0 and abs(inst-50000)<=1024 and row['frontend_instructions']>50000 and row['cycles']>0
        rows.append(row);save(out/'summary.json',rows);print(row,flush=True)
        if not row['window_passed']:raise RuntimeError('smoke failed; preserve evidence')
    save(out/'status.json',{'state':'complete','cases':3,'llm_oracle_complete':False})
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',type=Path,required=True);main(a.parse_args().out.resolve())
