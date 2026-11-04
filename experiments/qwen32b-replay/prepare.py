"""Prepare small replay contracts and one real-input transport/observer gate."""
import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/qwen32b-replay-20261104'
CAP=ROOT/'reports/qwen32b-timing-input-v4'
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'experiments/stage541-layer-sampling'),str(ROOT/'experiments/qwen32b-capture')]
from stream_native import Normalizer,make_header
from receive_stream import ChunkReader

def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def merge(rows):
    result=[]
    for a,b in sorted(rows):
        if result and a<=result[-1][1]:result[-1][1]=max(b,result[-1][1])
        else:result.append([a,b])
    return result

def main():
    OUT.mkdir(exist_ok=True)
    plan=json.loads((CAP/'timing-input-frozen-plan.json').read_text())
    inv=json.loads((CAP/'qwen32b-first-v1/inventory.json').read_text())
    markers=[json.loads(x) for x in (CAP/'qwen32b-first-v1/markers.jsonl').read_text().splitlines()]
    calls=[m for m in markers if m['event']=='PIM_GEMV_BEGIN'];ends={m['invocation_id']:m['seq'] for m in markers if m['event']=='PIM_GEMV_END'}
    rows=inv['cpu_page_ranges']+inv['code_page_ranges']+inv['matrix_page_ranges']+inv['vector_page_ranges']
    # Same global policy as Stage540: include all output byte ranges, too.
    rows += [[m['result_va']//4096,(m['result_va']+m['k']*4-1)//4096+1] for m in calls]
    ranges=merge(rows)
    vm=dict(event='VM_PAGES',asid=1,segments=[dict(va_base=a*4096,length=(b-a)*4096,page_size=4096) for a,b in ranges])
    config=json.loads((OUT/'baseline-64gib.proposed.json').read_text())
    config['scope']='32B selected-window baseline; 64GiB capacity approved 2026-11-04; no oracle or prefetch'
    save(OUT/'baseline.json',config)
    save(OUT/'global-vm-pages.json',vm)
    t=json.loads((CAP/'qwen32b-first-v1-transport.json').read_text());parts=t['streams']['selected']['parts']
    paths=[CAP/'traces/qwen32b-first-v1'/p['file'] for p in parts]
    identities=[dict(path=str(p),size=p.stat().st_size,mtime_ns=p.stat().st_mtime_ns) for p in paths]
    assert all(i['size']==p['bytes'] for i,p in zip(identities,parts))
    settings=dict(model='qwen32b',plan=plan,source='Windows accepted selected stream; no server trace file',
        remap={str(n):i+1 for i,n in enumerate(sorted(inv['registers']))},vm_map=vm,
        vm_sha256=hashlib.sha256(json.dumps(vm,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
        page_count=sum(b-a for a,b in ranges),config=config,
        mmu='/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage536-smollm17-pilot-v1/smollm2-17b/mmu.cfg',
        mmu_sha256='2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2',
        selected_plain_sha256=t['footer']['streams']['selected']['plain_sha256'],parts=parts,local_parts=identities)
    save(OUT/'settings.json',settings)
    jobs=json.loads((OUT/'jobs.proposed.json').read_text())['cases']
    for j in jobs:
        j['producer_result']='producer.json'
        warm=j['warmup_begin'];end=j['end']
        bands=[dict(begin=m['seq']-warm+1,end=ends[m['invocation_id']]-warm+1,base=m['matrix_va'],ldm=m['ldm_elements'],m=m['m'],k=m['k'],id=m['invocation_id']) for m in calls if m['seq']<end and ends[m['invocation_id']]>warm]
        j['bands']=bands
    save(OUT/'jobs.json',jobs)
    # Gate is a real 16K instruction slice, not a performance result or layout match to the full run.
    lines=[];first=None
    with gzip.GzipFile(fileobj=io.BufferedReader(ChunkReader(paths))) as f:
        for raw in f:
            if b'"event":"PIM_OP"' not in raw and first is None:continue
            row=json.loads(raw)
            if row['event']=='SAMPLE_SEGMENT':continue
            if first is None:first=row['seq']
            assert row['seq']==first+len(lines)
            lines.append((raw,row))
            if len(lines)==16385:break
    assert len(lines)==16385
    gate=dict(name='observer-gate',unit='gate-real-prefix',case='baseline',warmup_layers=0,warmup_begin=first,begin=first+512,end=first+16384,
              expected_pim=sum(r['event']=='PIM_OP' for _,r in lines[512:16384]),producer_result='producer.json')
    gate['bands']=[dict(begin=max(1,m['seq']-first+1),end=ends[m['invocation_id']]-first+1,base=m['matrix_va'],ldm=m['ldm_elements'],m=m['m'],k=m['k'],id=m['invocation_id']) for m in calls if m['seq']<gate['end'] and ends[m['invocation_id']]>first]
    pages=[]
    def add(va,n):pages.append([va//4096,(va+n-1)//4096+1])
    for _,r in lines:
        add(r['pc'],1)
        if r['event']=='PIM_OP':
            for k in range(32):add(r['matrix_va']+k*r['matrix_column_stride_bytes'],64)
            add(r['vector_va'],64)
        else:
            for a in r['memory_accesses']:add(a['va'],a['bytes'])
    gate_settings=dict(settings);gr=merge(pages)
    gate_settings['vm_map']=dict(event='VM_PAGES',asid=1,segments=[dict(va_base=a*4096,length=(b-a)*4096,page_size=4096) for a,b in gr])
    gate_settings['page_count']=sum(b-a for a,b in gr)
    gate_settings['vm_sha256']=hashlib.sha256(json.dumps(gate_settings['vm_map'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    n=Normalizer(settings['remap'])
    p=OUT/'gate.jsonl.gz'
    with p.open('xb') as raw:
        with gzip.GzipFile(fileobj=raw,mode='wb',compresslevel=1,mtime=0,filename='') as out:
            out.write((json.dumps(make_header(gate_settings,gate),separators=(',',':'))+'\n').encode())
            out.write((json.dumps(gate_settings['vm_map'],separators=(',',':'))+'\n').encode())
            for raw,row in lines:out.write(n.line(raw,row['seq'],first))
    save(OUT/'gate.json',dict(job=gate,settings=gate_settings,input_sha256=sha(p),bytes=p.stat().st_size))
    save(OUT/'AUTHORIZATION.json',dict(user_reply='启动 预估要多久？',capacity_reply='采用64 GiB模拟容量，继续启动',
         scope='14 baseline cases, frozen 7 units and 1/4-layer warmup; passive metrics; reuse accepted capture; no oracle/optimization matrix',
         capacity_change=dict(field='memory_hierarchy.rows',before=32768,after=65536),
         task_ram='observe_only_no_fixed_cap',host_available_min_gib=32,swap_max_bytes=0,address_space_gib=128,input_cpu=2,replay_cpu=6,
         deadline_utc='2026-11-04T09:32:00Z',deadline_reset=False,recorded_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
         source_capture_acceptance_sha256=sha(CAP/'timing-input-acceptance.json'),global_page_count=settings['page_count']))
    print(json.dumps(dict(status='prepared',gate_instructions=16384,gate_pim=gate['expected_pim'],gate_bytes=p.stat().st_size,global_pages=settings['page_count'])))

if __name__=='__main__':main()
