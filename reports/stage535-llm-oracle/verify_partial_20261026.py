"""Independent arithmetic/accounting verification of completed full-window cases."""
from pathlib import Path
import argparse,copy,hashlib,json,math,statistics
r=Path(__file__).resolve().parent
p=argparse.ArgumentParser()
p.add_argument('--evidence',nargs='+',default=['partial-evidence-20261026-0900'])
p.add_argument('--snapshot',default='status-20261026-verified.json')
p.add_argument('--output',default='PARTIAL_20261026.json')
p.add_argument('--require-complete',action='store_true')
p.add_argument('--cases',nargs='+',default=['baseline','pim_l1','pim_stlb','pim_pwc'],
    choices=['baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc'])
a=p.parse_args();roots=[r/x for x in a.evidence];output=(r/a.output).resolve()
assert output.parent==r and not output.exists() and a.cases[0]=='baseline'
assert len(a.cases)==len(set(a.cases))
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
manifests=[]
for e in roots:
    manifest=read(e/'DOWNLOADED_SHA256.json')
    assert all(sha(e/p)==h for p,h in manifest.items())
    manifests.append(dict(entries=len(manifest),sha256=sha(e/'DOWNLOADED_SHA256.json')))
contract=read(roots[0]/'capture/conversion.json')
assert all(read(e/'capture/conversion.json')==contract for e in roots)
campaign=read(roots[0]/'manifest.json')
assert all(read(e/'manifest.json')==campaign for e in roots)
assert all(sha(e/'mmu.cfg')==sha(roots[0]/'mmu.cfg') for e in roots)
layout_identity=read(roots[0]/'layout-identity.json')
assert all(read(e/'layout-identity.json')==layout_identity for e in roots)
n=contract['total_instructions']-contract['measurement_begin_event_seq']
assert n==301054853 and len(contract['decode_windows'])==16
assert [w['phase'] for w in contract['decode_windows']]==['warmup']*8+['measured']*8
rows=[];base_cycles=None;baseline_config=None;immutable=None
for case in a.cases:
    candidates=[e/'replays'/case for e in roots if (e/'replays'/case/'replay.json').is_file()]
    assert len(candidates)==1
    d=candidates[0];s=read(d/'replay.json')['summary'];m=s['measurement'];res=read(d/'results.json')
    config=read(d/'config.json')
    if case=='baseline':baseline_config=config
    expected=copy.deepcopy(baseline_config)
    if case!='baseline':
        expected['physical_layout']['manifest_in']=expected['physical_layout'].pop('manifest_out')
    if case in ('pim_l1','pim_stlb','pim_pwc'):
        expected['pim']['pim_perfect_'+case.removeprefix('pim_')]=True
        if case!='pim_pwc':expected['pim']['tlb_oracle_normal_lookup']=True
    elif case.startswith('pte_'):
        target=case.removeprefix('pte_')
        expected['pim'].update(pim_pte_cache_hit=target,pim_all_pte_hit_latency={'l1d':4,'l2':14,'llc':40}[target])
    assert config==expected, f'unexpected configuration difference: {case}'
    assert s['status']=='passed' and read(d/'validation.json')['status']=='passed'
    assert s['retired']==contract['total_instructions'] and m['retired']==m['instructions']==n
    assert m['warmup_instructions']==contract['measurement_begin_event_seq']
    assert s['decode_windows']==contract['decode_windows']
    for section in (s,m):
        assert section['translation_requests']==section['translation_responses']
        assert section['data_requests']==section['data_responses']
    ac=m['translation_accounting'];assert ac['retired_architectural_instructions']==n
    owners=ac['by_owner'];pim=[v for k,v in owners.items() if k.startswith('pim')]
    cycles=m['cycles'];ipc=n/cycles
    comparable=(s['physical_layout']['layout_sha256'],n,m['pim_instructions'],m['data_requests'],owners['cpu']['requests'])
    if base_cycles is None:base_cycles=cycles;immutable=comparable
    assert comparable==immutable
    assert immutable[0]==layout_identity['layout_sha256']
    red=1-cycles/base_cycles;speedup=base_cycles/cycles
    assert math.isclose(res['cycle_reduction'],red,abs_tol=1e-14)
    assert math.isclose(res['speedup'],speedup,abs_tol=1e-14)
    assert math.isclose(res['ipc'],ipc,abs_tol=1e-14)
    assert math.isclose(res['ipc_speedup'],speedup,abs_tol=1e-14)
    walks=sum(v['completed_walks'] for v in pim)
    l1=sum(v['l1']['tag_misses'] for v in pim)*1000/n
    stlb=sum(v['stlb']['tag_misses'] for v in pim)*1000/n
    walkpki=walks*1000/n
    mean=sum(v['walk_cycles'] for v in pim)/walks if walks else None
    assert math.isclose(res['pim']['l1_tag_miss_mpki'],l1,abs_tol=1e-14)
    assert math.isclose(res['pim']['stlb_tag_miss_mpki'],stlb,abs_tol=1e-14)
    assert math.isclose(res['pim']['ptw_pki'],walkpki,abs_tol=1e-14)
    assert res['pim']['mean_walk_cycles']==mean
    merged=sum(v['merged'] for v in pim)
    merged_walk=sum(v['merged_walk_path'] for v in pim)
    walk_path=sum(v['walk_path'] for v in pim)
    pte={level:sum(v['pte_transactions'][level] for v in pim) for level in pim[0]['pte_transactions']}
    assert res['pim']['merged_waiters']==merged and res['pim']['walk_path_requests']==walk_path
    assert res['pim']['pte_transactions']==pte
    assert walk_path==walks+merged_walk
    rows.append(dict(case=case,cycles=cycles,cycle_reduction_pct=red*100,speedup=speedup,ipc=ipc,
        host_wall_seconds=res['host_wall_seconds'],pim_l1_tag_miss_mpki=l1,pim_stlb_tag_miss_mpki=stlb,
        pim_ptw_pki=walkpki,pim_independent_walks=walks,pim_mean_walk_cycles=mean,
        pim_merged_waiters=merged,pim_merged_walk_path_waiters=merged_walk,pim_walk_path_requests=walk_path,
        pim_pte_transactions_by_first_owner=pte,
        pim_l1_effective_miss_mpki=sum(v['l1']['effective_misses'] for v in pim)*1000/n,
        pim_stlb_effective_miss_mpki=sum(v['stlb']['effective_misses'] for v in pim)*1000/n))
snap=read(r/a.snapshot);full=snap['campaigns']['stage535-full28-w8-m8-v1']
state=full['files']['state.json'];progress=full['files']['replay-progress.json']
complete=state['status']=='completed'
if a.require_complete:
    assert complete and state['phase']=='complete' and state['validated_cases']==7
    assert set(a.cases)==set(campaign['cases'])==set(progress['completed'])
    assert not progress['pending'] and not progress['running']
    assert not full['files']['live_controller_identity']['live']
    for case in a.cases:
        assert not full['cases'][case]['live_process_identity']['live']
        assert full['files']['results.json'][case]==full['cases'][case]['results.json']
        d=next(e/'replays'/case for e in roots if (e/'replays'/case/'results.json').is_file())
        assert read(d/'results.json')==full['files']['results.json'][case]
inspection=read(r/'inspection-20261026.json')
result=dict(status='passed',snapshot_at=snap['at'],scope=f'{len(a.cases)} of 7 full28 w8+m8 cases; verified snapshot',
    campaign_status=state['status'],completed_at=state['at'] if complete else None,
    verification=dict(expected_configuration_differences_only=True,require_complete=a.require_complete),
    source_identity=dict(binary_sha256=campaign['binary_sha256'],mmu_sha256=sha(roots[0]/'mmu.cfg')),
    downloaded_manifest_entries=sum(x['entries'] for x in manifests),downloaded_manifests=manifests,
    full_trace_instructions=contract['total_instructions'],measured_retired=n,measured_pim_instructions=12059136,
    layout_sha256=immutable[0],results=rows,remaining=progress,
    resource_snapshot_scope='last controller sample; not a fresh system resource measurement after completion',
    resources_gib={k:v/1024**3 for k,v in full['files']['resources-current.json'].items()},
    controller_elapsed_seconds=state['elapsed_seconds'],
    peak_sampled_process_tree_rss_gib=state['peak_sampled_process_tree_rss_bytes']/1024**3,
    captured_file_gib={k:v['bytes']/1024**3 for k,v in inspection['capture'].items() if k.endswith('.gz')},
    mean_completed_case_host_hours=statistics.mean(x['host_wall_seconds'] for x in rows)/3600,
    eta=None if complete else '2026-10-26 15:00-16:00 Asia/Shanghai if current replay rates persist; not guaranteed',
    metric_note='Natural tag misses and effective misses differ under Oracle; PTW counts independent walks only')
output.write_bytes((json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode())
print(json.dumps(result,ensure_ascii=False,indent=2))
