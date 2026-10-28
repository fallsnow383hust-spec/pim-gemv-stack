"""Predeclared 64-byte row-padding diagnostic after the five-pair slowdown."""
import hashlib,json,os,sys
from pathlib import Path
from guard import run,write_json,stamp
ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent/'stage537-scale-pilot-v1'
sys.path.append(str(PARENT))
import native_pilot as old
SUB=ROOT/'stride'
GROUPS=dict(old.GROUPS,cache=['mem_load_retired.l1_miss','mem_load_retired.l2_miss','mem_load_retired.l3_miss'])

def case(name,policy,group,pad,m=32768,n=32768):
    data=SUB/'native-data'/name;data.mkdir(parents=True,exist_ok=False)
    env=os.environ.copy();env.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
        LLM_RUN_PREFIX=str(data/'roi'),STAGE538_ROW_PADDING=str(pad))
    command=['taskset','-c','2',str(SUB/'native_shape'),str(m),str(n),'row',policy,'1','2']
    fds=();events=[]
    if group!='wall':
        events=['cycles:u','instructions:u']+[v+':u' for v in GROUPS[group]]
        cr,cw=os.pipe();ar,aw=os.pipe();fds=(cr,cw,ar,aw)
        env.update(LLM_PERF_CTL_FD=str(cw),LLM_PERF_ACK_FD=str(ar))
        command=['perf','stat','--no-big-num','-x',';','-o',str(data/'perf.csv'),'--delay=-1',
                 '--control=fd:'+str(cr)+','+str(aw),'-e','{'+','.join(events)+'}','--']+command
    try:run(SUB,name,command,180,env,fds)
    finally:
        for fd in fds:os.close(fd)
    c=json.loads((SUB/'runs'/name/'stdout.log').read_text());roi=json.loads((data/'roi.roi.json').read_text())
    assert c['row_padding_elements']==pad and c['cpu_before']==c['cpu_after']==2
    assert roi['minor_faults']==roi['major_faults']==0 and roi['measured_iterations']==2
    counts=old.parse_counts(data/'perf.csv',events) if events else None
    record={'name':name,'model_shape':'dense32768','group':group,'padding':pad,'case':c,'roi':roi,'counts':counts}
    write_json(data/'validated.json',record);return record

def main():
    assert json.loads((ROOT/'sim-results.json').read_text())['status']=='passed'
    SUB.mkdir(exist_ok=False)
    s=(ROOT/'native_shape.cpp').read_text()
    s=s.replace('static volatile float sink=0;','static volatile float sink=0;\nstatic size_t row_pitch=0;')
    s=s.replace('expand(a+i*n+j','expand(a+i*row_pitch+j')
    s=s.replace('const std::string layout=argv[3],policy=argv[4];',
        'const std::string layout=argv[3],policy=argv[4];\n'
        '        const size_t pad=std::getenv("STAGE538_ROW_PADDING")?std::stoull(std::getenv("STAGE538_ROW_PADDING")):0;\n'
        '        if(layout!="row" || (pad!=0 && pad!=32))throw std::runtime_error("bad padding diagnostic");row_pitch=n+pad;')
    s=s.replace('const size_t payload=m*n*2,','const size_t payload=m*row_pitch*2,')
    s=s.replace('if(bytes>2ULL*1024*1024*1024)', 'if(bytes>2ULL*1024*1024*1024+2*1024*1024)')
    s=s.replace('for(size_t j=0;j<n;++j)a[i*n+j]=bf16(weight(i,j));',
        'for(size_t j=0;j<row_pitch;++j)a[i*row_pitch+j]=bf16(j<n?weight(i,j):1.0f);')
    s=s.replace('<<",\\"khz_before\\":"<<khz_before',
        '<<",\\"row_padding_elements\\":"<<pad<<",\\"row_pitch_elements\\":"<<row_pitch<<",\\"khz_before\\":"<<khz_before')
    assert 'row_padding_elements' in s and 'a+i*n+j' not in s
    (SUB/'native_shape.cpp').write_text(s,newline='\n')
    (SUB/'perf_window.h').write_bytes((ROOT/'perf_window.h').read_bytes())
    write_json(SUB/'CONTRACT.json',{'time':stamp(),'shape':[32768,32768],'layout':'row','padding_elements':[0,32],
        'page_policies':['4k','thp'],'repeats':{'wall':5,'load_walk':3,'retired_combined':3,'cache':3},
        'planned':56,'warmup':1,'measured':2,'rationale':'Same logical matrix and arithmetic; 0 versus 64 bytes per-row padding tests stride/cache sensitivity. Does not by itself identify a specific cache index function.',
        'source_sha256':hashlib.sha256(s.encode()).hexdigest(),'parent_native_binary_sha256':hashlib.sha256((ROOT/'native_shape').read_bytes()).hexdigest()})
    run(SUB,'native-compile',['g++','-std=c++17','-O3','-Wall','-Wextra','-ffp-contract=off',
        '-mavx512f','-mavx512bw','-mavx2','-DLLM_PAIRED_BOUNDARY_WARM',str(SUB/'native_shape.cpp'),'-o',str(SUB/'native_shape')],180)
    for pad in (0,32):
        for policy in ('4k','thp'):case(f'native-gate-{pad}-{policy}',policy,'cache',pad,64,96)
    records=[]
    for group in GROUPS:
        for rep in range(5 if group=='wall' else 3):
            for pad in ([0,32] if rep%2==0 else [32,0]):
                for policy in (['4k','thp'] if (rep+pad//32)%2==0 else ['thp','4k']):
                    name=f'native-pad{pad}-{group}-r{rep+1}-{policy}'
                    write_json(SUB/'state.json',{'time':stamp(),'status':'running','completed':len(records),'planned':56,'case':name})
                    r=case(name,policy,group,pad);r['repeat']=rep+1;records.append(r)
                    write_json(SUB/'partial.json',records)
    write_json(SUB/'results.json',{'time':stamp(),'status':'passed','completed':56,'planned':56,'records':records,
        'binary_sha256':hashlib.sha256((SUB/'native_shape').read_bytes()).hexdigest()})
    write_json(SUB/'state.json',{'time':stamp(),'status':'passed','completed':56,'planned':56})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        write_json(ROOT/'stride-failure.json',{'time':stamp(),'status':'failed','error':repr(exc)});raise
