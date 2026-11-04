"""Independent first-input acceptance; no simulator, estimator, or performance claim."""
import array
import gzip
import hashlib
import io
import json
import math
import sys
import time
from local_common import ROOT,REPORT,guard,save,single_cpu
from audit_small_stream import Intervals
from receive_stream import ChunkReader
sys.path.insert(0,str(ROOT/'experiments/stage541-layer-sampling'))
from policy import build_plan
sys.path.insert(0,str(REPORT/'source/python-deps'))
import orjson
from timing_input import CONTRACT_SHA, FIRST, check_cpu_row, check_pim_row, check_stream_header, check_stream_identity, check_transport, check_workload, read_verified, require


def contract(markers,layers,model):
    plan=build_plan(markers,layers,model)
    base=Intervals();keep=Intervals()
    for unit in plan['units']:
        base.add(unit['warmup_begins']['4'],unit['end'])
        keep.add(unit['warmup_begins']['4'],unit['end']+int(unit['end']<plan['source_total']))
    calls=[c for c in markers if c['event']=='PIM_GEMV_BEGIN']
    decodes=[c for c in markers if c['event']=='DECODE_BEGIN'];controls=[]
    for token in range(2):
        controls.append(dict(seq=decodes[token]['seq'],decode_index=token,segment=0,keep=base.has(decodes[token]['seq'])))
        token_calls=calls[token*(7*layers+1):(token+1)*(7*layers+1)]
        for j in range(layers+1):
            seq=token_calls[7*j]['seq'];controls.append(dict(seq=seq,decode_index=token,segment=j+1,keep=base.has(seq)))
    return plan,base,keep,calls,controls


def main(*, timing_only=False, label='qwen32b-first-v1', resource_guard=guard):
    if not __debug__: raise RuntimeError('audit requires Python assertions')
    single_cpu();resource_guard();started=time.time();d=REPORT/label
    transport=json.loads((REPORT/(label+'-transport.json')).read_text())
    require(transport['status']=='complete', 'no complete trace: '+transport['status'])
    if timing_only:
        check_transport(transport,label)
        check_workload(json.loads((d/'workload.json').read_bytes()),json.loads((d/'routing.json').read_bytes()),
                       read_verified(FIRST/'input-contract.json',CONTRACT_SHA),traced=True)
    markers=[json.loads(s) for s in (d/'markers.jsonl').read_text().splitlines()]
    identity=check_stream_identity(markers)
    plan,base,keep,calls,controls=contract(markers,64,'Qwen2.5-32B-Instruct-first-input')
    assert [u['layer']+1 for u in plan['units'] if u['layer'] is not None]==[1,11,32,53,64]
    summary=markers[-1];inv=json.loads((d/'inventory.json').read_text())
    if timing_only:
        require(summary['native_boundary_observer'] and not summary['observer_boundary_open']
                and summary['observer_amx_calls']>0 and summary['measurement_started'], 'capture observer coverage')
        ends={r['invocation_id']:r['seq'] for r in markers if r['event']=='PIM_GEMV_END'}
        require(len(ends)==len(calls) and all(c['seq']<ends[c['invocation_id']] for c in calls),
                'missing or reversed GEMV boundary')
        require(all(ends[c['invocation_id']]<=n['seq'] for c,n in zip(calls,calls[1:])), 'overlapping GEMV calls')
    assert summary['application_exit_code']==0 and summary['core_id']==2 and summary['thread_id']==0
    assert summary['observer_roi_gemv_calls']==len(calls)==898
    assert summary['suppressed_reference_instructions']==0 and summary['pim_instructions']==62469120
    shapes=[(5120,5120),(5120,1024),(5120,1024),(5120,5120),(5120,27648),(5120,27648),(27648,5120)]
    matrix=Intervals();vector=Intervals();byid={};bits={};pim_counts={}
    for i,c in enumerate(calls):
        assert (c['m'],c['k'])==(shapes[i%449%7] if i%449<448 else (5120,152064))
        assert c['ldm_elements']==c['m'] and c['result_dtype']=='fp32' and c['accumulator_pairs']==4 and c['beta']==0
        assert c['invocation_id'] not in byid;byid[c['invocation_id']]=c
        matrix.bytes(c['matrix_va'],c['m']*c['k']*2);vector.bytes(c['vector_va'],c['m']*2)
        if base.has(c['seq']):
            n=(c['m']//32)*(c['k']//32);bits[c['invocation_id']]=bytearray((n+7)//8);pim_counts[c['invocation_id']]=0
    assert matrix.rows()==inv['matrix_page_ranges'] and vector.rows()==inv['vector_page_ranges']
    assert inv['sample_layers']==64 and inv['pim_instructions']==summary['pim_instructions']
    assert inv['cpu_instructions']==summary['cpu_instructions'] and inv['cpu_instructions']+inv['pim_instructions']==plan['source_total']
    expected_pim=sum((byid[n]['m']//32)*(byid[n]['k']//32) for n in bits)
    assert expected_pim==13424640,'frozen union PIM count'
    pcs=set(inv['pcs']);regs=set(inv['registers']);cpu=Intervals()
    for a,b in inv['cpu_page_ranges']:cpu.add(a,b)
    paths=[REPORT/'traces'/label/p['file'] for p in transport['streams']['selected']['parts']]
    gzip_hash=hashlib.sha256() if timing_only else None
    for path,part in zip(paths,transport['streams']['selected']['parts']):
        h=hashlib.sha256();size=0
        with path.open('rb') as f:
            while b:=f.read(8*1024*1024):
                h.update(b);size+=len(b);resource_guard()
                if gzip_hash is not None:gzip_hash.update(b)
        assert size==part['bytes'] and h.hexdigest()==part['sha256'],'stored compressed chunk SHA'
    if gzip_hash is not None:require(gzip_hash.hexdigest()==transport['streams']['selected']['sha256'],'gzip SHA')
    ranges=keep.rows();interval=0;next_seq=ranges[0][0];count=0;control_index=0;raw_hash=hashlib.sha256();counts={'cpu':0,'pim':0};last_seq=-1;last_cpu=None;last_event=None
    with gzip.GzipFile(fileobj=io.BufferedReader(ChunkReader(paths),buffer_size=1024*1024)) as stream:
        for raw in stream:
            raw_hash.update(raw);row=orjson.loads(raw)
            expected_control=controls[control_index] if control_index<len(controls) else None
            if check_stream_header(row,expected_control,identity):
                control_index+=1;continue
            assert interval<len(ranges) and row['seq']==next_seq,'missing, extra, reordered, or out-of-policy record'
            next_seq+=1
            if next_seq==ranges[interval][1]:
                interval+=1
                if interval<len(ranges):next_seq=ranges[interval][0]
            assert row['pc'] in pcs
            for key in ['source_registers','destination_registers','address_source_registers']:assert set(row[key])<=regs
            if row['seq']==last_seq+1:
                assert row['cpu_instruction_index']==last_cpu+int(last_event=='CPU_INSTR'),'CPU instruction index continuity'
            last_seq=row['seq'];last_cpu=row['cpu_instruction_index'];last_event=row['event']
            if row['event']=='CPU_INSTR':
                counts['cpu']+=1
                if timing_only:check_cpu_row(row)
                for a in row['memory_accesses']:
                    assert a['bytes']>0
                    for p in range(a['va']//4096,(a['va']+a['bytes']-1)//4096+1):assert cpu.has(p)
            else:
                assert row['event']=='PIM_OP';counts['pim']+=1;c=byid[row['invocation_id']]
                assert row['invocation_id'] in bits,'unexpected PIM in lookahead'
                if timing_only:
                    require(c['seq']<=row['seq']<ends[c['invocation_id']], 'PIM outside its GEMV boundary')
                    check_pim_row(row,c,pim_counts[row['invocation_id']],plan['register_names'])
                assert row['matrix_column_stride_bytes']==c['m']*2 and row['valid_m']==row['valid_outputs']==32
                delta=row['matrix_va']-c['matrix_va'];assert delta>=0
                column,rest=divmod(delta,c['m']*2);assert column%32==0 and rest%64==0
                mi,ki=rest//64,column//32;assert mi<c['m']//32 and ki<c['k']//32
                assert row['vector_va']==c['vector_va']+mi*64
                tile=ki*(c['m']//32)+mi;byte,bit=divmod(tile,8);seen=bits[row['invocation_id']]
                assert not seen[byte]&(1<<bit),'duplicate tile';seen[byte]|=1<<bit;pim_counts[row['invocation_id']]+=1
            count+=1
            if count%100000==0:save('timing-input-progress.json' if timing_only else 'first-capture-audit-progress.json',dict(records=count,expected=inv['kept_records'],at=time.time(),resource=resource_guard()))
    assert interval==len(ranges) and control_index==132 and count==inv['kept_records']==sum(b-a for a,b in ranges)
    assert counts['pim']==expected_pim
    for n,value in pim_counts.items():assert value==(byid[n]['m']//32)*(byid[n]['k']//32)
    assert raw_hash.hexdigest()==transport['footer']['streams']['selected']['plain_sha256']
    result=dict(status='passed_input_integrity',started=started,ended=time.time(),counts=counts,control_frames=control_index,
        full_source_instructions=plan['source_total'],full_pim_instructions=summary['pim_instructions'],selected_records=count,
        selected_plain_sha256=raw_hash.hexdigest(),all_selected_tiles_once=True,frozen_contiguous_windows_complete=True,
        full_gemv_matrix_vector_inventory_equal=True,selected_cpu_inventory_contained=True,
        identity_scope='strict single-owner marker metadata and collector counters; native instruction rows have no per-row core/thread fields',
        independent_full_cpu_inventory_for_32b=False,scope='input/selected stream integrity; full CPU inventory implementation separately validated on small model; no sampling representative-error or performance certification')
    if timing_only:
        resource_guard()
        result.update(profile='timing-input-v1',strict_numeric='not_required_not_evaluated',performance_measured=False)
        save('timing-input-frozen-plan.json',plan)
        save('timing-input-acceptance.json',result)
    else:
        numeric=compare_final_row(d, REPORT/'qwen32b-reference')
        result.update(strict_numeric=numeric)
        save('first-capture-numeric.json',numeric)
        save('first-capture-frozen-plan.json',plan)
        save('first-capture-input-acceptance.json',result)


def compare_final_row(capture,reference):
    a=array.array('f');a.frombytes((capture/'final-logits.f32').read_bytes())
    b=array.array('f');b.frombytes((reference/'logits.f32').read_bytes()[-152064*4:]);assert len(a)==len(b)==152064
    assert all(math.isfinite(v) for v in a) and all(math.isfinite(v) for v in b)
    outside=sum(abs(v-w)>.02+.002*abs(w) for v,w in zip(a,b));argmax=max(range(len(a)),key=a.__getitem__)==max(range(len(b)),key=b.__getitem__)
    return dict(passed=outside==0 and argmax,outside_tolerance=outside,logits=len(a),atol=.02,rtol=.002,max_abs=max(abs(v-w) for v,w in zip(a,b)),argmax_equal=argmax,scope='captured final row only; no assertion for all intermediate activations')


if __name__=='__main__':
    try:main()
    except BaseException as e:save('first-capture-audit-failure.json',dict(error=repr(e),at=time.time()));raise
