"""Compare fixed windows with a complete matrix using one shared physical layout."""
import concurrent.futures
import hashlib
import itertools
import json
import queue
import sys
from pathlib import Path
from sim_guard import run,write_json,stamp,STOP

ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent/'stage537-scale-pilot-v1'
sys.path.append(str(PARENT))
import parametric_pilot as old
M,N=2048,4096
BLOCKS=N//128
PER_BLOCK=4+4*(M//32)
POSITIONS=[0,16,31]
MODES=['baseline','pim_l1','pim_stlb']
CPUS=queue.Queue()
for c in (2,4,6):CPUS.put(c)

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def mappings():
    return {'event':'VM_PAGES','asid':1,'segments':[
        {'va_base':0x400000,'length':M*N*2,'page_size':4096},
        {'va_base':1<<40,'length':M*2,'page_size':4096}]}

def part(layout,start,blocks):
    d={'M':M,'N':N,'output_blocks':blocks,'first_output_block':start,
       'layout':layout,'matrix_base':0x400000,'vector_base':1<<40}
    yield from itertools.islice(old.events(d),PER_BLOCK*blocks)

def prepare():
    directory=ROOT/'sim-inputs';directory.mkdir(exist_ok=False)
    specs=[]
    for layout in ('column','row'):
        for history,start in [('full',0)]+[(h,p) for h in ('local','history') for p in POSITIONS]:
            key=f'{layout}-{history}-{start}'
            count=BLOCKS if history=='full' else 1
            parts=[(0,BLOCKS),(0,BLOCKS)] if history=='full' else (
                [(start,1),(start,1)] if history=='local' else [(0,BLOCKS),(0,start),(start,1)])
            warm=sum(b for _,b in parts[:-1])*PER_BLOCK
            trace=directory/(key+'.jsonl');seq=0
            with trace.open('x') as f:
                f.write(json.dumps({'event':'TRACE_HEADER','schema':'pim-mixed-trace-v12',
                    'measurement_begin_event_seq':warm,'decode_windows':[]})+'\n')
                f.write(json.dumps(mappings())+'\n')
                for first,blocks in parts:
                    for op in part(layout,first,blocks):
                        op['event_seq']=seq;f.write(json.dumps(op,separators=(',',':'))+'\n');seq+=1
            assert seq==warm+count*PER_BLOCK
            spec={'key':key,'layout':layout,'history':history,'start_block':start,'measured_blocks':count,
                  'warmup_instructions':warm,'measured_instructions':count*PER_BLOCK,
                  'pim_instructions':count*4*(M//32),'trace':str(trace),
                  'trace_sha256':sha(trace),'trace_bytes':trace.stat().st_size}
            specs.extend(dict(spec,oracle=mode,name=key+'-'+mode) for mode in MODES)
    assert len(specs)==42
    # Full trace has the same semantic records as the already tested generated source.
    for layout in ('column','row'):
        p=directory/(layout+'-full-0.jsonl')
        d={'M':M,'N':N,'output_blocks':BLOCKS,'first_output_block':0,'layout':layout,
           'matrix_base':0x400000,'vector_base':1<<40}
        with p.open() as f:
            next(f);next(f)
            for actual,expected in itertools.zip_longest(f,old.events(d)):
                assert actual is not None and expected is not None and json.loads(actual)==expected
    write_json(ROOT/'sim-plan.json',{'time':stamp(),'shape':[M,N],'page_inventory':4097,
        'strata':[[0,10],[11,21],[22,31]],'positions':POSITIONS,'weights':[11,11,10],
        'full_trace_events_equal_stage537_generator':True,'specs':specs})
    return specs

def execute(spec,create=False):
    cpu=CPUS.get()
    try:
        d=ROOT/'sim-data'/spec['name'];d.mkdir(parents=True,exist_ok=False)
        manifest=ROOT/'layout.json'
        cfg=old.config(spec['oracle'],manifest,create)
        cfg['schema']='stage538-sampling-calibration-v1'
        cfg['scope']='whole-matrix or fixed-window GEMV; no full LLM'
        cfg['assumptions']['frontend']='Generated PIM operations and accumulator resets, ready address registers. No assembled CPU loop. A full matrix history/prefix is supplied only where the case specifies it.'
        cfg['stage538_window']={k:spec[k] for k in ('history','start_block','measured_blocks','warmup_instructions')}
        config=d/'config.json';result=d/'result.json';write_json(config,cfg)
        run(ROOT,'sim-'+spec['name'],['taskset','-c',str(cpu),str(PARENT/'release/pim_ooo'),
            str(config),str(old.PARENT/'configs/stage510_decode_mmu.cfg'),spec['trace'],str(result)],180)
        s=json.loads(result.read_text())['summary'];r=s['measurement']
        assert s['status']=='passed' and r['retired']==r['instructions']==spec['measured_instructions']
        assert r['pim_instructions']==spec['pim_instructions']
        assert s['physical_layout']['data_pages']==4097
        a=r['translation_accounting']['by_owner'];owners=[a[k] for k in ('pim_matrix','pim_vector','pim_other')]
        rec=dict(spec,cycles=r['cycles'],retired=r['retired'],
            l1_tag_misses=sum(o['l1']['tag_misses'] for o in owners),
            stlb_tag_misses=sum(o['stlb']['tag_misses'] for o in owners),
            l1_effective_misses=sum(o['l1']['effective_misses'] for o in owners),
            stlb_effective_misses=sum(o['stlb']['effective_misses'] for o in owners),
            independent_walks=sum(o['completed_walks'] for o in owners),merged=sum(o['merged'] for o in owners),
            layout_sha256=s['physical_layout']['layout_sha256'],inventory_sha256=s['physical_layout']['inventory_sha256'],
            manifest_sha256=sha(manifest),result_sha256=sha(result),cpu=cpu)
        write_json(d/'validated.json',rec)
        return rec
    finally:CPUS.put(cpu)

def main():
    native=json.loads((ROOT/'native-results.json').read_text())
    assert native['status']=='passed' and native['completed']==176
    assert sha(PARENT/'release/pim_ooo')=='97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739'
    specs=prepare();rows=[]
    write_json(ROOT/'sim-state.json',{'time':stamp(),'status':'running','completed':0,'planned':42,'case':specs[0]['name']})
    rows.append(execute(specs[0],True))
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        pending={pool.submit(execute,s):s['name'] for s in specs[1:]}
        try:
            for future in concurrent.futures.as_completed(pending):
                row=future.result();rows.append(row)
                write_json(ROOT/'sim-partial.json',rows)
                write_json(ROOT/'sim-state.json',{'time':stamp(),'status':'running','completed':len(rows),'planned':42,'last_completed':row['name']})
        except Exception:
            STOP.set()
            for f in pending:f.cancel()
            raise
    assert len(rows)==42 and len({r['manifest_sha256'] for r in rows})==1
    assert len({r['layout_sha256'] for r in rows})==1
    write_json(ROOT/'sim-results.json',{'time':stamp(),'status':'passed','completed':42,'planned':42,
        'shape':[M,N],'binary_sha256':sha(PARENT/'release/pim_ooo'),'results':rows,
        'limitations':['deterministic 3-position estimator, not unbiased random sampling',
        'full history is replayed in history cases; no claim of a history-free simulation speedup',
        'measurement boundaries drain; reference does not drain between all blocks',
        'PIM-only synthetic GEMV; no complete LLM or solver']})
    write_json(ROOT/'sim-state.json',{'time':stamp(),'status':'passed','completed':42,'planned':42})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        STOP.set();write_json(ROOT/'sim-state.json',{'time':stamp(),'status':'failed','error':repr(exc)})
        raise
