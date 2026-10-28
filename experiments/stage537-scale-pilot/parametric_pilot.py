"""Generated full-page output-block pilots; never extrapolate to whole models."""
import hashlib
import json
import os
from pathlib import Path
from guard import run,write_json,stamp

ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent/'stage534-validation-r1/stage534-split-pim-v1-source'
ATTEMPT=os.environ.get('STAGE537_SIM_ATTEMPT','')
assert ATTEMPT in ('','r2')
DATA=ROOT/('sim-data'+('-'+ATTEMPT if ATTEMPT else ''))
STATE=ROOT/('sim-state'+('-'+ATTEMPT if ATTEMPT else '')+'.json')
SHAPES=[('toy-full',256,256,2),('qwen32-block',5120,27648,1),
        ('qwen72-block',8192,29568,1),('llama405-block',16384,53248,1),('dense32768-block',32768,32768,1)]
ORACLES=['baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc']

def events(d):
    seq=0;m=d['M'];n=d['N'];row=d['layout']=='row'
    for unit in range(2):
        for b in range(d['output_blocks']):
            for slot in range(4):
                yield {'event':'CPU_OP','event_seq':seq,'asid':1,'pc':0x400000+slot*8,
                    'operation':'VXORPS','address_source_registers':[], 'source_registers':[],
                    'destination_registers':[64+slot*2,65+slot*2]}
                seq+=1
            for i in range(0,m,32):
                for slot in range(4):
                    o=(d['first_output_block']+b)*128+slot*32
                    j={'event':'PIM_OP','event_seq':seq,'asid':1,'pc':0x401000+slot*8,
                        'operation':'PIM_VMM_ACC','address_source_registers':[128,129,130],
                        'source_registers':[64+2*slot,65+2*slot], 'destination_registers':[64+2*slot,65+2*slot],
                        'valid_m':32,'valid_outputs':32,'vector_va':d['vector_base']+i*2,
                        'matrix_va':d['matrix_base']+2*(i*n+o if row else o*m+i),
                        'matrix_layout':'row-major' if row else 'column-major'}
                    j['matrix_row_stride_bytes' if row else 'matrix_column_stride_bytes']=2*(n if row else m)
                    yield j;seq+=1

def descriptor(m,n,blocks,layout):
    d={'schema':'pim-parametric-pilot-v1','M':m,'N':n,'output_blocks':blocks,'first_output_block':0,
       'layout':layout,'matrix_base':0x400000,'vector_base':1<<40,
       'scope':'first output-block geometry pilot, touched-page inventory; no full-model or representative sample claim'}
    pages=set()
    for op in events(d):
        if op['event']!='PIM_OP':continue
        stride=op.get('matrix_row_stride_bytes',op.get('matrix_column_stride_bytes'))
        for addr in [op['matrix_va']+i*stride for i in range(32)]+[op['vector_va']]:
            pages.update(range(addr//4096,(addr+63)//4096+1))
    segments=[]
    for page in sorted(pages):
        va=page*4096
        if segments and segments[-1]['va_base']+segments[-1]['length']==va:segments[-1]['length']+=4096
        else:segments.append({'va_base':va,'length':4096,'page_size':4096})
    d['vm_pages']={'event':'VM_PAGES','asid':1,'segments':segments}
    d['expected_page_count']=len(pages)
    d['instructions_per_unit']=blocks*(4+4*(m//32))
    d['pim_per_unit']=blocks*4*(m//32)
    return d

def config(oracle,manifest,create=False):
    c=json.loads((PARENT/'configs/stage534-singlebase'/f'{oracle}.json').read_text())
    c['schema']='stage537-full-pages-pilot-v1'
    c['scope']='shape-derived output-block pilot; full page timing, not whole LLM'
    c['assumptions']['frontend']='Generated PIM operations and accumulator resets; address registers start ready. No assembled CPU loop, GPR/config producers, attention, KV or full-model instruction stream.'
    c['pim']['pim_address_mode']='full_pages'
    c['assumptions']['pim_address_contract']='Full operand page coverage; one mapping request per distinct 4KiB region per instruction; PA footprint derives from real timed replies'
    c['physical_layout']={'policy':'champsim','seed':None,'manifest_out' if create else 'manifest_in':str(manifest)}
    c['simulation']={'summary_only':True,'max_cycles':20000000}
    return c

def execute(directory,name,desc_path,oracle,manifest,create=False):
    cfg=directory/(name+'.config.json');write_json(cfg,config(oracle,manifest,create))
    result=directory/(name+'.json')
    run(ROOT,'sim-'+(ATTEMPT+'-' if ATTEMPT else '')+name,['taskset','-c','2',str(ROOT/'release/pim_ooo'),str(cfg),
        str(PARENT/'configs/stage510_decode_mmu.cfg'),str(desc_path),str(result)],180)
    s=json.loads(result.read_text())['summary']
    if s['status']!='passed' or s['measurement']['retired']<=0:raise ValueError('Failed/empty simulation')
    return s

def main():
    if json.loads((ROOT/'parametric-build-gate.json').read_text())['status']!='passed':raise RuntimeError('Gate incomplete')
    rows=[];equivalence=[]
    for label,m,n,blocks in SHAPES:
        for layout in ['column','row']:
            directory=DATA/(label+'-'+layout);directory.mkdir(parents=True,exist_ok=False)
            d=descriptor(m,n,blocks,layout);path=directory/'descriptor.json'
            # One JSON record: the legacy CLI first inspects the first record's schema.
            path.write_text(json.dumps(d,separators=(',',':'))+'\n')
            manifest=directory/'layout.json';baseline=None
            for oracle in ORACLES if label=='toy-full' else ORACLES[:3]:
                name=label+'-'+layout+'-'+oracle
                write_json(STATE,{'time':stamp(),'status':'running','case':name,'completed':len(rows),'planned':38})
                s=execute(directory,name,path,oracle,manifest,oracle=='baseline')
                roi=s['measurement']
                if roi['retired']!=d['instructions_per_unit'] or roi['pim_instructions']!=d['pim_per_unit']:
                    raise ValueError('Instruction/ROI coverage mismatch')
                if oracle=='baseline':baseline=s
                rows.append({'name':name,'shape':[m,n],'layout':layout,'oracle':oracle,
                    'descriptor_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                    'layout_manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest(),
                    'output_blocks':blocks,'first_output_block':0,'page_inventory':d['expected_page_count'],
                    'instructions':roi['retired'],'pim_instructions':roi['pim_instructions'],'cycles':roi['cycles'],
                    'speedup':baseline['measurement']['cycles']/roi['cycles'],
                    'cycle_reduction':1-roi['cycles']/baseline['measurement']['cycles']})
                write_json(ROOT/'sim-partial.json',rows)
            if label=='toy-full':
                trace=directory/'materialized.jsonl'
                with trace.open('w') as out:
                    out.write(json.dumps({'event':'TRACE_HEADER','schema':'pim-mixed-trace-v12',
                        'measurement_begin_event_seq':d['instructions_per_unit'],'decode_windows':[]})+'\n')
                    out.write(json.dumps(d['vm_pages'])+'\n')
                    for event in events(d):out.write(json.dumps(event)+'\n')
                plain=execute(directory,label+'-'+layout+'-materialized',trace,'baseline',manifest)
                for key in ['cycles','retired','translation_requests','mmu','measurement']:
                    if plain[key]!=baseline[key]:raise ValueError('Generated/materialized mismatch: '+key)
                equivalence.append({'layout':layout,'status':'passed','keys':['cycles','retired','translation_requests','mmu','measurement'],
                    'descriptor_bytes':path.stat().st_size,'materialized_bytes':trace.stat().st_size})
    write_json(ROOT/'sim-results.json',{'time':stamp(),'status':'passed','completed':len(rows),'planned':38,
        'data_directory':DATA.name,'attempt':ATTEMPT,
        'binary_sha256':hashlib.sha256((ROOT/'release/pim_ooo').read_bytes()).hexdigest(),
        'mmu_config_sha256':hashlib.sha256((PARENT/'configs/stage510_decode_mmu.cfg').read_bytes()).hexdigest(),
        'results':rows,'generated_materialized_equivalence':equivalence,
        'limitations':['1 warmup + 1 measurement operator block; not decode tokens',
        'large shapes use first 128 outputs only with full reduction; not statistical samples',
        'only requested-page inventory; not full-model physical layout or history',
        'PIM requests plus accumulator resets; no full CPU/attention/KV stream',
        '2 groups/96-cycle compute/10-cycle return unchanged; abstract PIM supply']})
    write_json(STATE,{'time':stamp(),'status':'passed','completed':len(rows),'planned':38})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        write_json(ROOT/('sim-failure'+('-'+ATTEMPT if ATTEMPT else '')+'.json'),{'time':stamp(),'error':str(exc)})
        write_json(STATE,{'time':stamp(),'status':'failed','error':str(exc)})
        raise
