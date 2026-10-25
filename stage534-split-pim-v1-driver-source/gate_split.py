"""Small synthetic local acceptance only; never reads real traces or models."""
import argparse, copy, hashlib, json, os, subprocess
from pathlib import Path

def save(path,obj):
    with path.open('x',encoding='utf-8') as f: json.dump(obj,f,indent=2)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--new',type=Path,required=True); p.add_argument('--old',type=Path)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();a.new=a.new.resolve();a.old=a.old.resolve() if a.old else None;a.source=a.source.resolve();a.output=a.output.resolve()
    a.output.mkdir(parents=True,exist_ok=False)
    mmu=a.source/'configs/stage510_decode_mmu.cfg'
    events=[]; boundary=0
    for i in range(36):
        pair=i%12; regs=[64+pair*2,65+pair*2]
        events.append(dict(event='PIM_OP',operation='PIM_VMM_ACC',pc=0x400000,asid=1,
            source_registers=regs,destination_registers=regs,address_source_registers=[128,129,130],
            matrix_va=0x200000+(i%8)*4096+(i%2)*64,vector_va=0x220000,
            matrix_column_stride_bytes=64,valid_m=32,valid_outputs=32))
        events.append(dict(event='CPU_INSTR',pc=0x400010,asid=1,cpu_opcode='VADDPS',
            source_registers=regs,destination_registers=[96+pair],address_source_registers=[],memory_accesses=[]))
        if i%4==0: events.append(dict(event='CPU_INSTR',pc=0x400020,asid=1,cpu_opcode='VMOVUPS',
            source_registers=[],destination_registers=[110],address_source_registers=[131],
            memory_accesses=[dict(va=0x230000+(i%8)*64,bytes=64,write=False)]))
        if i==5: boundary=len(events)
    for i,e in enumerate(events):e['event_seq']=i
    trace=a.output/'synthetic.jsonl'
    with trace.open('x') as f:
        for e in [dict(event='TRACE_HEADER',schema='pim-mixed-trace-v10',measurement_begin_event_seq=boundary,decode_windows=[]),
            dict(event='VM_MAP',asid=1,segments=[dict(page_size=4096,length=0x40000,va_base=0x200000,pa_base=0x800000)]),*events]:f.write(json.dumps(e)+'\n')
    def run(exe,cfg,label,fail=False):
        cp=a.output/(label+'.config.json');op=a.output/(label+'.json');save(cp,cfg)
        with (a.output/(label+'.log')).open('x') as f:
            r=subprocess.run([str(exe),str(cp),str(mmu),str(trace),str(op)],stdout=f,stderr=subprocess.STDOUT,timeout=120,
                env=dict(os.environ,PIM_HOST_ASYNC='0'))
        if fail:
            assert r.returncode!=0,label+' unexpectedly accepted';return
        assert r.returncode==0,label+' failed';return json.loads(op.read_text())
    def profile(path):
        cfg=json.loads(path.read_text());cfg['simulation']=dict(summary_only=False,max_cycles=1000000)
        cfg['physical_layout']=dict(policy='champsim',seed=None,manifest_in=str(a.output/'layout.json'))
        return cfg
    def lifecycle(result):
        rows=[r for r in result['instructions'] if 'bounded_backend' in r]
        assert len(rows)==36
        for r in rows:
            t=r['bounded_backend']
            assert r['issued']==t['accepted'] and t['accepted']>=max(r['translations_done'],r['address_ready'])
            assert t['merge_start']>=r['data_ready'] and t['accumulator_ready']==r['data_ready']
            assert r['completed']==t['core_completed'] and r['completed']>=t['merge_done']>=t['return_done']>=t['compute_done']
        byid={r['id']:r for r in result['instructions']}
        for r in result['instructions']:
            for producer in r['source_producers']:
                if producer in byid and 'bounded_backend' in byid[producer]:
                    use=r['bounded_backend']['merge_start'] if 'bounded_backend' in r else r['issued']
                    assert use>=byid[producer]['completed'],'early RAW wakeup'
        s=result['summary']['bounded_backend'];whole=s['counters'];measured=s['measurement_counters']
        assert whole['completed']==36 and measured['completed']==30
        assert whole['returned_bytes']==36*128 and measured['returned_bytes']==30*128
        assert sum(whole['group_completed'])==36 and sum(whole['lane_returned_bytes'])==36*128
        elapsed=sum(r['completed']-r['issued'] for r in rows)
        assert elapsed==sum(whole[k] for k in ['queue_wait','data_service','compute_service','result_buffer_wait','return_wait','return_service','merge_wait','merge_service','core_wait'])
        for field,start,end in [('group','service_start','compute_done'),('return_lane','return_start','return_done')]:
            for owner in {r['bounded_backend'][field] for r in rows}:
                ts=sorted([r['bounded_backend'] for r in rows if r['bounded_backend'][field]==owner],key=lambda t:t[start])
                if field=='group':
                    cfg=s['config']
                    assert all(b[start]>=x['compute_start']+cfg['compute_interval'] for x,b in zip(ts,ts[1:])),field+' interval'
                    for t in ts:
                        assert sum(q['service_start']<=t['service_start']<q['buffered'] for q in ts)<=cfg['compute_slots_per_group']
                else: assert all(b[start]>=x[end] for x,b in zip(ts,ts[1:])),field+' overlap'
        assert whole['merge_wait']==whole['accumulator_wait']+whole['merge_resource_wait']
        for section in (result['summary'],result['summary']['measurement']):
            ac=section['translation_accounting'];own=ac['by_owner']
            assert ac['retired_architectural_instructions']==section['retired']
            for v in own.values():
                assert v['requests']==v['completed']
                assert v['merged_walk_path']<=v['walk_path']
                for level in ('l1','stlb'):
                    q=v[level];assert q['tag_hits']+q['tag_misses']==q['tag_lookups']
                    assert q['tag_lookups']+q['oracle_bypasses']==q['probes']
            instructions=section.get('pim_instructions',section.get('translation_bottleneck',{}).get('pim_instructions'))
            assert instructions is not None
            assert sum(v['requests'] for k,v in own.items() if k.startswith('pim'))==instructions*2
        return rows
    outcomes={};layout=None;reference=None
    for path in sorted((a.source/'configs/stage534-singlebase').glob('*.json')):
        cfg=profile(path)
        if reference is None:
            cfg['physical_layout'].pop('manifest_in');cfg['physical_layout']['manifest_out']=str(a.output/'layout.json')
        result=run(a.new,cfg,'bounded-'+path.stem); rows=lifecycle(result)
        sha=result['summary']['physical_layout']['layout_sha256']
        if layout is None: layout=sha
        assert layout==sha
        if path.stem=='baseline':reference=result
        outcomes[path.stem]={'cycles':result['summary']['cycles'],'layout_sha256':sha}
        print('PASS bounded',path.stem,flush=True)
    assert reference is not None
    rows=[r['bounded_backend'] for r in reference['instructions'] if 'bounded_backend' in r]
    assert len({r['group'] for r in rows})==2,'trace failed to exercise two mapped groups'
    assert any(x['group']!=y['group'] and max(x['compute_start'],y['compute_start'])<min(x['compute_done'],y['compute_done']) for x in rows for y in rows),'no group parallelism'
    base=profile(a.source/'configs/stage534-singlebase/baseline.json')
    c=copy.deepcopy(base);c['simulation']['summary_only']=True
    compact=run(a.new,c,'summary-only')
    compact_summary=copy.deepcopy(compact['summary']);full_summary=copy.deepcopy(reference['summary'])
    # Output-mode flag and native creation versus manifest read are expected
    # metadata differences. Every simulated counter and layout hash must match.
    for summary in [compact_summary,full_summary]:
        summary.pop('summary_only');summary['physical_layout'].pop('source')
    assert compact_summary==full_summary,'summary-only changed simulated behavior'
    for groups in (1,4):
        c=copy.deepcopy(base);c['pim']['bounded_backend']['groups']=groups
        lifecycle(run(a.new,c,'groups-'+str(groups)))
    c=copy.deepcopy(base);c['pim']['bounded_backend'].update(compute_cycles=1,compute_interval=1,return_beat_cycles=200,result_slots_per_group=1,queue_per_group=1)
    slow=run(a.new,c,'slow-return');lifecycle(slow)
    assert slow['summary']['bounded_backend']['counters']['result_buffer_wait']>0
    c=copy.deepcopy(base);c['pim']['bounded_backend']['data_cycles']=64
    supply=run(a.new,c,'fixed-supply');lifecycle(supply)
    assert supply['summary']['bounded_backend']['measurement_counters']['data_service']==30*64
    c=copy.deepcopy(base);c['pim']['bounded_backend'].update(compute_cycles=24,compute_interval=3,compute_slots_per_group=3)
    pipelined=run(a.new,c,'finite-pipeline');lifecycle(pipelined)
    assert any(x['bounded_backend']['group']==y['bounded_backend']['group'] and x['id']<y['id'] and
        y['bounded_backend']['compute_start']<x['bounded_backend']['compute_done'] for x in pipelined['instructions'] for y in pipelined['instructions']
        if 'bounded_backend' in x and 'bounded_backend' in y),'pipeline never overlapped'
    for field,value in [('groups',3),('result_bytes',64),('compute_cycles',0),('compute_interval',0),('compute_slots_per_group',0)]:
        c=copy.deepcopy(base);c['pim']['bounded_backend'][field]=value;run(a.new,c,'reject-'+field,True)
    c=copy.deepcopy(base);c['pim']['latency']=96;run(a.new,c,'reject-mixed-legacy-fields',True)
    legacy=0
    if a.old:
        for path in sorted((a.source/'configs/stage532-singlebase').glob('*.json')):
            for mode in ('matrix_base_vector','expanded'):
                c=profile(path);c['pim']['pim_address_mode']=mode
                before=run(a.old,c,'old-'+path.stem+'-'+mode);after=run(a.new,c,'legacy-'+path.stem+'-'+mode)
                assert before==after,'legacy full JSON changed: '+path.stem+'/'+mode;legacy+=1
        print('PASS legacy full JSON equality',legacy,flush=True)
    save(a.output/'verification.json',dict(status='passed',synthetic_pim_instructions=36,measured_pim_instructions=30,
        bounded_oracle_cases=8,additional_backend_cases=5,summary_only_equality=True,invalid_config_rejections=6,legacy_equal_cases=legacy,
        layout_sha256=layout,outcomes=outcomes,formal_experiments_started=False,
        binary_sha256=hashlib.sha256(a.new.read_bytes()).hexdigest()))
    print('PASS integration gate',flush=True)

if __name__=='__main__':main()
