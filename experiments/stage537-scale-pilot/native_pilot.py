"""Small, serial native matrix pilot, strict per-ROI PMU and page validation."""
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
from guard import run,write_json,stamp

ROOT=Path(__file__).resolve().parent
GROUPS={
    'wall':[],
    'load_walk':['dtlb_load_misses.stlb_hit','dtlb_load_misses.walk_completed',
                 'dtlb_load_misses.walk_active','dtlb_load_misses.walk_pending'],
    'retired_combined':['mem_inst_retired.stlb_miss_loads','mem_inst_retired.stlb_miss_stores'],
}
SHAPES=[('qwen32-ffn',5120,27648),('qwen72-ffn',8192,29568),
        ('llama405-ffn',16384,53248),('dense32768',32768,32768)]

def parse_counts(path,names):
    result={}
    for row in csv.reader(path.read_text().splitlines(),delimiter=';'):
        if len(row)<5 or row[2].strip() not in names:continue
        event=row[2].strip()
        if event in result or not row[0].strip().isdigit() or float(row[4])!=100 or int(row[3])<=0:
            raise ValueError('Invalid/multiplexed event: '+str(row))
        result[event]=int(row[0].strip())
    if set(result)!=set(names):raise ValueError('Missing PMU events')
    if not result['instructions:u'] or not result['cycles:u']:raise ValueError('Empty ROI')
    return result

def case(name,m,n,layout,policy,group,measured=2):
    data=ROOT/'native-data'/name;data.mkdir(parents=True,exist_ok=False)
    env=os.environ.copy();env.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
        LLM_RUN_PREFIX=str(data/'roi'))
    command=['taskset','-c','2',str(ROOT/'native_shape'),str(m),str(n),layout,policy,'1',str(measured)]
    fds=();events=[]
    if group!='wall':
        events=['cycles:u','instructions:u']+[v+':u' for v in GROUPS[group]]
        cr,cw=os.pipe();ar,aw=os.pipe();fds=(cr,cw,ar,aw)
        env.update(LLM_PERF_CTL_FD=str(cw),LLM_PERF_ACK_FD=str(ar))
        command=['perf','stat','--no-big-num','-x',';','-o',str(data/'perf.csv'),
                 '--delay=-1','--control=fd:'+str(cr)+','+str(aw),'-e','{'+','.join(events)+'}',
                 '--']+command
    try:run(ROOT,name,command,180,env,fds)
    finally:
        for fd in fds:os.close(fd)
    result=json.loads((ROOT/'runs'/name/'stdout.log').read_text())
    roi=json.loads((data/'roi.roi.json').read_text())
    if roi['minor_faults'] or roi['major_faults']:raise ValueError('ROI contains page faults')
    if roi['measured_iterations']!=measured:raise ValueError('ROI length mismatch')
    counts=parse_counts(data/'perf.csv',events) if events else None
    metrics={'wall_ms_per_gemv':roi['wall_us']/1000/measured}
    if counts:
        instr=counts['instructions:u'];cycles=counts['cycles:u'];metrics['cpi']=cycles/instr
        if group=='load_walk':
            hit=counts['dtlb_load_misses.stlb_hit:u'];walk=counts['dtlb_load_misses.walk_completed:u']
            active=counts['dtlb_load_misses.walk_active:u']
            metrics.update(read_l1_path_proxy_mpki=1000*(hit+walk)/instr,
                read_stlb_hit_mpki=1000*hit/instr,read_ptw_pki=1000*walk/instr,
                read_wcpi=active/instr,read_walker_active_fraction=active/cycles,
                read_walks_per_gemv=walk/measured)
        else:metrics['retired_read_write_stlb_miss_mpki']=1000*(
            counts['mem_inst_retired.stlb_miss_loads:u']+counts['mem_inst_retired.stlb_miss_stores:u'])/instr
    record={'name':name,'group':group,'case':result,'roi':roi,'counts':counts,'metrics':metrics,
            'scope':'one predeclared pilot repetition; no confidence interval or full-model extrapolation'}
    write_json(data/'validated.json',record)
    return record

def main():
    gate=ROOT/'build-gate-r2.json'
    if json.loads(gate.read_text())['status']!='passed':raise RuntimeError('Simulator contract gate incomplete')
    run(ROOT,'native-compile',['g++','-std=c++17','-O3','-Wall','-Wextra','-ffp-contract=off',
        '-mavx512f','-mavx512bw','-mavx2','-DLLM_PAIRED_BOUNDARY_WARM',
        str(ROOT/'native_shape.cpp'),'-o',str(ROOT/'native_shape')],180)
    run(ROOT,'native-disassembly',['objdump','-d','-C',str(ROOT/'native_shape')],30)
    disassembly=(ROOT/'runs/native-disassembly/stdout.log').read_text()
    if 'zmm' not in disassembly or 'vmulps' not in disassembly or 'column_gemv(' not in disassembly or 'row_gemv(' not in disassembly:
        raise ValueError('Missing expected AVX512 kernel code')
    binary_hash=hashlib.sha256((ROOT/'native_shape').read_bytes()).hexdigest()
    write_json(ROOT/'native-build.json',{'time':stamp(),'binary_sha256':binary_hash,
        'isa':'explicit AVX512 FP32 multiply/add with BF16 storage conversion; no AMX or oneDNN',
        'sources':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in ['native_shape.cpp','perf_window.h']}})
    for layout in ['column','row']:
        for policy in ['4k','thp']:
            case('native-gate-'+layout+'-'+policy,64,96,layout,policy,'load_walk')
    records=[]
    for model,m,n in SHAPES:
        for layout in ['column','row']:
            for group in GROUPS:
                # Alternate paired page order by PMU group, predeclared before results.
                policies=['thp','4k'] if group=='load_walk' else ['4k','thp']
                for policy in policies:
                    name='native-'+model+'-'+layout+'-'+policy+'-'+group
                    write_json(ROOT/'native-state.json',{'time':stamp(),'status':'running','case':name,'completed':len(records),'planned':48})
                    record=case(name,m,n,layout,policy,group);record['model_shape']=model;records.append(record)
                    write_json(ROOT/'native-partial.json',records)
    write_json(ROOT/'native-results.json',{'time':stamp(),'status':'passed','planned':48,'completed':len(records),
        'binary_sha256':binary_hash,'records':records,'limitations':[
        'shape-derived operators, not full LLM inference or full scientific solver',
        'one pilot repetition per condition/group; timings are not statistical speedup claims',
        'row/column use different matched kernels; page pairs use identical kernel',
        'THP page-policy effect is not a pure TLB oracle; L1 event is a path proxy']})
    write_json(ROOT/'native-state.json',{'time':stamp(),'status':'passed','completed':48,'planned':48})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        write_json(ROOT/'native-failure.json',{'time':stamp(),'status':'failed','error':str(exc)})
        raise
