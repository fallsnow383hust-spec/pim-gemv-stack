"""Validate fresh full_pages real-model cases, then form matched speedups.

May run on the server or an exported local snapshot. Never starts experiments.
"""
import hashlib
import json
from pathlib import Path
import sys

MODES=('baseline','pim_l1','pim_stlb')
N=50839817
P=1671168
LAYOUT='29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8'


def validate(summary,config):
    s=summary;m=s['measurement']
    assert s['stage522']['pim_address_mode']=='full_pages','wrong address model'
    assert config['pim']['pim_address_mode']=='full_pages'
    assert s['status']=='passed'
    assert s['instructions']==s['retired']==104077657
    assert m['instructions']==m['retired']==N
    assert m['pim_instructions']==P and m['pim_isa']['completed']==P
    assert m['warmup_instructions']==53237840
    assert s['physical_layout']['layout_sha256']==LAYOUT
    assert s['physical_layout']['data_pages']==861008
    for obj in (s,m):
        assert obj['translation_requests']==obj['translation_responses']
        assert obj['data_requests']==obj['data_responses']
        assert sum(obj['cycle_partition'].values())==obj['cycles']
    assert m['translation']['pim']['requests']>2*P,'full-page path did not expand'
    assert m['stage522']['full_ordering_footprint_ranges']==56010240
    b=s['bounded_backend']['measurement_counters']
    assert b['accepted']==b['started']==b['completed']==P
    assert sum(b['group_started'])==sum(b['group_completed'])==P
    assert b['returned_bytes']==sum(b['lane_returned_bytes'])==128*P
    assert b['compute_service']==96*P
    a=m['translation_accounting'];assert a['retired_architectural_instructions']==N
    owners=a['by_owner'];pim=[owners[k] for k in ('pim_matrix','pim_vector','pim_other')]
    for o in owners.values():
        assert o['requests']==o['completed']
        for level in ('l1','stlb'):
            t=o[level]
            assert t['tag_hits']+t['tag_misses']==t['tag_lookups']
            assert t['effective_hits']+t['effective_misses']==t['probes']
    assert sum(o['requests'] for o in pim)==m['translation']['pim']['requests']
    walks=sum(o['completed_walks'] for o in pim)
    metrics=dict(cycles=m['cycles'],retired=N,pim_instructions=P,ipc=N/m['cycles'],
                 cpu_translation_requests=owners['cpu']['requests'],
                 pim_translation_requests=sum(o['requests'] for o in pim),
                 independent_pim_walks=walks,merged_pim_waiters=sum(o['merged'] for o in pim),
                 merged_pim_walk_path=sum(o['merged_walk_path'] for o in pim),
                 mean_pim_walk_cycles=sum(o['walk_cycles'] for o in pim)/walks if walks else None)
    for level in ('l1','stlb'):
        for kind in ('tag_misses','effective_misses'):
            value=sum(o[level][kind] for o in pim)
            metrics['pim_'+level+'_'+kind]=value
            metrics['pim_'+level+'_'+kind+'_mpki']=value*1000/N
    if config['pim']['pim_perfect_l1'] or config['pim']['pim_perfect_stlb']:
        assert walks==0
    return metrics


def main(root, output_name='replay-validation.json'):
    assert output_name in ('replay-validation.json','replay-validation-local.json')
    base_cfg=json.loads((root/'replays/baseline/config.json').read_text())
    rows=[];pending=[]
    for mode in MODES:
        d=root/'replays'/mode
        if not (d/'process-complete.json').exists():pending.append(mode);continue
        cfg=json.loads((d/'config.json').read_text())
        for field in ('core','memory_hierarchy','physical_layout','simulation','translation_prefetch'):
            assert cfg[field]==base_cfg[field],(mode,field)
        delta={k:(base_cfg['pim'][k],v) for k,v in cfg['pim'].items() if base_cfg['pim'][k]!=v}
        expected={} if mode=='baseline' else {
            'pim_perfect_l1' if mode=='pim_l1' else 'pim_perfect_stlb':(False,True),
            'tlb_oracle_normal_lookup':(False,True)}
        assert delta==expected,(mode,delta)
        raw=(d/'replay.json').read_bytes();s=json.loads(raw)['summary']
        row=dict(mode=mode,sha256=hashlib.sha256(raw).hexdigest(),**validate(s,cfg))
        row['source_trace']='Existing frozen full mixed trace; no big-input rehash'
        rows.append(row)
    baseline=next((r for r in rows if r['mode']=='baseline'),None)
    if baseline:
        for r in rows:
            assert r['cpu_translation_requests']==baseline['cpu_translation_requests']
            assert r['pim_translation_requests']==baseline['pim_translation_requests']
            r['cycle_reduction']=1-r['cycles']/baseline['cycles']
            r['speedup']=baseline['cycles']/r['cycles']
            r['ipc_speedup']=r['ipc']/baseline['ipc']
    # A local export cannot inspect the server filesystem. The online check
    # additionally verifies the original trace has not changed since launch.
    plan=json.loads((root/'replay-plan.json').read_text())
    source=plan['source_trace'];p=Path(source['path'])
    source_check='server filesystem identity unavailable in this local export'
    if p.exists():
        st=p.stat()
        assert (st.st_size,st.st_mtime_ns,st.st_ino,st.st_dev)==(
            source['bytes'],source['mtime_ns'],source['inode'],source['device'])
        source_check='size/mtime/device/inode unchanged; original capture SHA reused'
    result=dict(status='passed' if len(rows)==3 else 'partial',validated=rows,pending=pending,
                source_check=source_check,mpki_denominator='all retired architectural instructions in the same decode ROI',
                scope='full 24 layers, 1 warmup + 1 measured decode; no steady-state claim')
    # Local verification has a different filesystem-access statement. Preserve
    # the exported, final server validation verbatim and use a separate output.
    target=root/output_name
    if target.exists() and json.loads(target.read_text()).get('status')=='passed':
        assert json.loads(target.read_text())==result,'do not overwrite a changed final result'
    else:target.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))


if __name__=='__main__':
    main(Path(sys.argv[1]),sys.argv[2] if len(sys.argv)>2 else 'replay-validation.json')
