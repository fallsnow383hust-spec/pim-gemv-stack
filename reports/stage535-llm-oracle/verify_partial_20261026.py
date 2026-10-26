"""Independent arithmetic/accounting verification of four completed full-window cases."""
from pathlib import Path
import hashlib,json,math,statistics
r=Path(__file__).resolve().parent;e=r/'partial-evidence-20261026-0900'
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
manifest=read(e/'DOWNLOADED_SHA256.json')
assert all(sha(e/p)==h for p,h in manifest.items())
contract=read(e/'capture/conversion.json')
n=contract['total_instructions']-contract['measurement_begin_event_seq']
assert n==301054853 and len(contract['decode_windows'])==16
assert [w['phase'] for w in contract['decode_windows']]==['warmup']*8+['measured']*8
rows=[];base_cycles=None;layout=None;immutable=None
for case in ('baseline','pim_l1','pim_stlb','pim_pwc'):
    d=e/'replays'/case;s=read(d/'replay.json')['summary'];m=s['measurement'];res=read(d/'results.json')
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
    rows.append(dict(case=case,cycles=cycles,cycle_reduction_pct=red*100,speedup=speedup,ipc=ipc,
        host_wall_seconds=res['host_wall_seconds'],pim_l1_tag_miss_mpki=l1,pim_stlb_tag_miss_mpki=stlb,
        pim_ptw_pki=walkpki,pim_independent_walks=walks,pim_mean_walk_cycles=mean,
        pim_l1_effective_miss_mpki=sum(v['l1']['effective_misses'] for v in pim)*1000/n,
        pim_stlb_effective_miss_mpki=sum(v['stlb']['effective_misses'] for v in pim)*1000/n))
snap=read(r/'status-20261026-verified.json');full=snap['campaigns']['stage535-full28-w8-m8-v1']
inspection=read(r/'inspection-20261026.json')
result=dict(status='passed',snapshot_at=snap['at'],scope='4 of 7 full28 w8+m8 cases; preliminary partial report',
    downloaded_files=len(manifest),downloaded_sha256_manifest_sha256=sha(e/'DOWNLOADED_SHA256.json'),
    full_trace_instructions=contract['total_instructions'],measured_retired=n,measured_pim_instructions=12059136,
    layout_sha256=immutable[0],results=rows,remaining=full['files']['replay-progress.json'],
    resources_gib={k:v/1024**3 for k,v in full['files']['resources-current.json'].items()},
    captured_file_gib={k:v['bytes']/1024**3 for k,v in inspection['capture'].items() if k.endswith('.gz')},
    mean_completed_case_host_hours=statistics.mean(x['host_wall_seconds'] for x in rows)/3600,
    eta='2026-10-26 15:00-16:00 Asia/Shanghai if current replay rates persist; not guaranteed',
    metric_note='Natural tag misses and effective misses differ under Oracle; PTW counts independent walks only')
(r/'PARTIAL_20261026.json').write_bytes((json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode())
print(json.dumps(result,ensure_ascii=False,indent=2))
