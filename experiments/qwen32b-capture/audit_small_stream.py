"""Independent full-stream audit against frozen Stage541 policy and tiled coverage."""
import bisect
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import time
from local_common import ROOT,REPORT,guard,save,single_cpu
from receive_stream import ChunkReader
sys.path.insert(0,str(ROOT/'experiments/stage541-layer-sampling'))
from policy import build_plan
sys.path.insert(0,str(REPORT/'source/python-deps'))
import orjson


class Intervals:
    def __init__(self):self.keys=[];self.ends=[]
    def add(self,a,b):
        i=bisect.bisect_right(self.keys,a)
        if i and self.ends[i-1]>=a:i-=1;a=self.keys[i];b=max(b,self.ends[i])
        j=i
        while j<len(self.keys) and self.keys[j]<=b:b=max(b,self.ends[j]);j+=1
        self.keys[i:j]=[a];self.ends[i:j]=[b]
    def bytes(self,va,n):self.add(va//4096,(va+n-1)//4096+1)
    def rows(self):return [list(v) for v in zip(self.keys,self.ends)]
    def has(self,n):
        i=bisect.bisect_right(self.keys,n)-1
        return i>=0 and n<self.ends[i]


def opened(label,name,transport):
    paths=[REPORT/'traces'/label/p['file'] for p in transport['streams'][name]['parts']]
    # Parts were independently hashed on write; gzip CRC/footer and whole-plain SHA are checked below.
    return gzip.GzipFile(fileobj=io.BufferedReader(ChunkReader(paths),buffer_size=1024*1024))


def main():
    single_cpu();guard();started=time.time();label='small-compat-v2'
    transport=json.loads((REPORT/(label+'-transport.json')).read_text());assert transport['status']=='complete'
    d=REPORT/label
    markers=[json.loads(s) for s in (d/'markers.jsonl').read_text().splitlines()]
    plan=build_plan(markers,24,'smollm2-17b-new-compatibility-gate')
    inventory=json.loads((d/'inventory.json').read_text())
    keep=Intervals()
    for unit in plan['units']:keep.add(unit['warmup_begins']['4'],unit['end']+int(unit['end']<plan['source_total']))
    calls=[x for x in markers if x['event']=='PIM_GEMV_BEGIN'];call_by_id={x['invocation_id']:x for x in calls}
    slots={};pim_per_call={};matrix=Intervals();vector=Intervals()
    for c in calls:
        assert c['m']==c['ldm_elements'] and c['m']%32==0 and c['k']%32==0
        n=(c['m']//32)*(c['k']//32);slots[c['invocation_id']]=bytearray((n+7)//8);pim_per_call[c['invocation_id']]=0
        matrix.bytes(c['matrix_va'],c['m']*c['k']*2);vector.bytes(c['vector_va'],c['m']*2)
    code=Intervals();cpu=Intervals();cpu_pages=set();regs=set();pcs=set();dependencies={};counts=dict(cpu=0,pim=0,selected=0,controls=0)
    full_hash=hashlib.sha256();selected_hash=hashlib.sha256();seq=0
    with opened(label,'full',transport) as full,opened(label,'selected',transport) as selected:
        for raw in full:
            full_hash.update(raw);row=orjson.loads(raw);event=row['event']
            if event=='SAMPLE_SEGMENT':
                counts['controls']+=1;chosen=next(selected);assert chosen==raw,'ordered boundary frame mismatch';selected_hash.update(chosen);continue
            assert row['seq']==seq,'full instruction sequence gap'
            if keep.has(seq):
                chosen=next(selected);assert chosen==raw,'online filter differs bytewise from frozen offline policy'
                selected_hash.update(chosen);counts['selected']+=1
            pc=row['pc']
            if pc not in pcs:pcs.add(pc);code.bytes(pc,1)
            signature=(row['source_registers'],row['destination_registers'],row['address_source_registers'])
            if dependencies.get(pc)!=signature:
                dependencies[pc]=signature
                for values in signature:regs.update(values)
            if event=='CPU_INSTR':
                counts['cpu']+=1
                for access in row['memory_accesses']:
                    a=access['va']//4096;b=(access['va']+access['bytes']-1)//4096
                    if a==b:cpu_pages.add(a)
                    else:cpu_pages.update(range(a,b+1))
            else:
                assert event=='PIM_OP';counts['pim']+=1;c=call_by_id[row['invocation_id']]
                assert row['matrix_column_stride_bytes']==c['m']*2 and row['valid_m']==row['valid_outputs']==32
                delta=row['matrix_va']-c['matrix_va'];assert delta>=0
                column,rest=divmod(delta,c['m']*2);assert column%32==0 and rest%64==0
                m_tile,k_tile=rest//64,column//32
                assert m_tile<c['m']//32 and k_tile<c['k']//32
                assert row['vector_va']==c['vector_va']+m_tile*64
                tile=k_tile*(c['m']//32)+m_tile;byte,bit=divmod(tile,8);bits=slots[c['invocation_id']]
                assert not(bits[byte]&(1<<bit)),'duplicate PIM tile';bits[byte]|=1<<bit;pim_per_call[c['invocation_id']]+=1
            seq+=1
            if seq%100000==0:
                r=guard();assert time.time()<json.loads((REPORT/'small-gate-deadline.json').read_text())['deadline_epoch'],'original small gate deadline'
                save('small-audit-progress.json',dict(seq=seq,total=plan['source_total'],counts=counts,resource=r,elapsed=time.time()-started))
        assert selected.read(1)==b'','extra selected record'
    assert seq==plan['source_total']
    assert counts['cpu']==inventory['cpu_instructions'] and counts['pim']==inventory['pim_instructions']
    assert counts['selected']==inventory['kept_records']
    for page in sorted(cpu_pages):cpu.add(page,page+1)
    for c in calls:assert pim_per_call[c['invocation_id']]==(c['m']//32)*(c['k']//32)
    for key,actual in [('code_page_ranges',code.rows()),('cpu_page_ranges',cpu.rows()),('matrix_page_ranges',matrix.rows()),('vector_page_ranges',vector.rows()),('registers',sorted(regs)),('pcs',sorted(pcs))]:assert inventory[key]==actual,key+' full inventory mismatch'
    assert full_hash.hexdigest()==transport['footer']['streams']['full']['plain_sha256']
    assert selected_hash.hexdigest()==transport['footer']['streams']['selected']['plain_sha256']
    save('small-stream-audit.json',dict(status='passed',started=started,ended=time.time(),counts=counts,source_total=seq,full_plain_sha256=full_hash.hexdigest(),selected_plain_sha256=selected_hash.hexdigest(),online_equals_offline_bytewise=True,full_global_inventory_equal=True,all_pim_tiles_once=True,policy=plan['policy_id'],scope='new 1.7B compatibility gate; not a 32B capture result'))
    save('small-frozen-plan.json',plan)


if __name__=='__main__':
    try:main()
    except BaseException as e:save('small-stream-audit-failure.json',dict(error=repr(e),at=time.time()));raise
