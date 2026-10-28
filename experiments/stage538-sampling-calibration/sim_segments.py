"""Partition all 32 outputs blocks into length 8/16 to isolate boundary bias."""
import concurrent.futures,hashlib,json,queue
from pathlib import Path
import sim_calibrate as sim
from sim_guard import write_json,stamp,STOP
ROOT=Path(__file__).resolve().parent

def main():
    assert json.loads((ROOT/'stride/results.json').read_text())['status']=='passed'
    original=json.loads((ROOT/'sim-results.json').read_text());assert original['status']=='passed'
    layout_hash=sim.sha(ROOT/'layout.json')
    assert sim.sha(sim.PARENT/'release/pim_ooo')==original['binary_sha256']
    directory=ROOT/'segment-inputs';directory.mkdir(exist_ok=False);specs=[]
    for layout in ('column','row'):
        for length in (8,16):
            for start in range(0,sim.BLOCKS,length):
                key=f'{layout}-segments{length}-{start}';trace=directory/(key+'.jsonl');warm=(sim.BLOCKS+start)*sim.PER_BLOCK;seq=0
                with trace.open('x') as f:
                    f.write(json.dumps({'event':'TRACE_HEADER','schema':'pim-mixed-trace-v12',
                        'measurement_begin_event_seq':warm,'decode_windows':[]})+'\n')
                    f.write(json.dumps(sim.mappings())+'\n')
                    for first,blocks in [(0,sim.BLOCKS),(0,start),(start,length)]:
                        for op in sim.part(layout,first,blocks):
                            op['event_seq']=seq;seq+=1;f.write(json.dumps(op,separators=(',',':'))+'\n')
                assert seq==warm+length*sim.PER_BLOCK
                spec={'key':key,'layout':layout,'history':'segments'+str(length),'start_block':start,
                    'measured_blocks':length,'warmup_instructions':warm,'measured_instructions':length*sim.PER_BLOCK,
                    'pim_instructions':length*4*(sim.M//32),'trace':str(trace),'trace_sha256':sim.sha(trace),'trace_bytes':trace.stat().st_size}
                specs.extend(dict(spec,oracle=o,name=key+'-'+o) for o in sim.MODES)
    assert len(specs)==36
    write_json(ROOT/'segments-plan.json',{'time':stamp(),'planned':36,'shape':[sim.M,sim.N],'specs':specs,
        'scope':'Complete disjoint coverage of all output blocks, not subsampling; isolate drain-boundary effects at lengths 8/16. No fitted correction applied.',
        'reference':'sim-results.json full cases; identical binary and shared global layout'})
    sim.CPUS=queue.Queue()
    for cpu in (2,6):sim.CPUS.put(cpu)
    rows=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        pending={pool.submit(sim.execute,s):s['name'] for s in specs}
        try:
            for f in concurrent.futures.as_completed(pending):
                r=f.result();r.update(data_directory='sim-data/'+r['name'],run_name='sim-'+r['name'],attempt='segments')
                rows.append(r);write_json(ROOT/'segments-partial.json',rows)
                write_json(ROOT/'segments-state.json',{'time':stamp(),'status':'running','completed':len(rows),'planned':36,'last_completed':r['name']})
        except Exception:
            STOP.set()
            for f in pending:f.cancel()
            raise
    assert len(rows)==36 and {r['manifest_sha256'] for r in rows}=={layout_hash}
    write_json(ROOT/'segments-results.json',{'time':stamp(),'status':'passed','completed':36,'planned':36,
        'binary_sha256':original['binary_sha256'],'results':rows})
    write_json(ROOT/'segments-state.json',{'time':stamp(),'status':'passed','completed':36,'planned':36})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        STOP.set();write_json(ROOT/'segments-state.json',{'time':stamp(),'status':'failed','error':repr(exc)});raise
