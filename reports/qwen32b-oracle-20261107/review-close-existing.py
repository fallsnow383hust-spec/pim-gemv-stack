"""Read existing acceptance only; no audit or simulation execution."""
import csv,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import REPORT,SERVER,BIN,LAYOUT,GIB,read,save,sha,pin,verify_manifest
pin();verify_manifest(REPORT)
def review_local(name):
    d = REPORT / 'accepted' / name
    a = read(d / 'acceptance.json')
    audit = read(d / 'independent-audit.json')
    r = read(d / 'result.json')
    m = read(d / 'metrics.json')
    producer = read(d / 'producer.json')
    sender = read(REPORT / 'sender' / name / 'sender-result.json')
    pair = read(d / 'paired-result.json')
    base = read(REPORT / 'baseline-index.json')[pair['baseline']]
    assert a['status'] == 'accepted' and a['job'] == name
    assert sha(d / 'independent-audit.json') == a['audit_sha256']
    assert audit['status'] == 'passed' and audit['simulated_again'] is False
    assert r['status'] == sender['status'] == 'validated'
    assert r['simulator_returncode'] == sender['verification_ssh_returncode'] == 0
    assert r == sender['server'] and r['simulator_sha256'] == BIN
    assert producer['status'] == 'complete'
    assert producer['normalized_plain_sha256'] == base['normalized_plain_sha256'] == sender['transport']['normalized_plain_sha256']
    assert m == r['metrics'] == audit['metrics']
    assert m['layout_sha256'] == base['layout_sha256'] == LAYOUT
    assert m['retired'] == base['retired'] and m['pim_instructions'] == base['pim_instructions']
    assert pair == a['paired'] and pair['baseline_cycles'] == base['cycles'] and pair['oracle_cycles'] == m['cycles']
    assert pair['baseline_output_sha256'] == base['output_sha256']
    assert sha(d / 'output.json') == pair['oracle_output_sha256']
    hashes = read(d / 'sha256.json')
    assert hashes == r['hashes']
    for n, digest in hashes.items():
        if n != 'walk-events.bin':
            assert sha(d / n) == digest, n
    pack = read(d / 'walker-pack.json')
    assert pack['lossless_verified'] is True
    assert pack['raw_sha256'] == a['walker_raw_sha256'] == hashes['walk-events.bin']
    assert pack['gzip_sha256'] == a['walker_gzip_sha256'] == sha(d / 'walk-events.bin.gz')
    assert pack['gzip_bytes'] == a['walker_gzip_bytes'] == (d / 'walk-events.bin.gz').stat().st_size
    assert pack['raw_bytes'] == audit['walk_rows'] * 128 < 128 << 20
    assert not (d / 'walk-events.bin').exists()
    export = read(d / 'export/metrics.json')
    assert export['simulation_executed'] is False
    assert export['source']['sha256'] == sha(d / 'output.json')
    assert export['raw_summary'] == read(d / 'output.json')['summary']
    ra = read(d / 'resource-audit.json')
    assert ra['status'] == 'passed_sampled_resources' and ra['max_swap'] == 0
    assert min(ra['min_available'], ra['min_disk_free']) >= 32 * GIB
    assert not (REPORT / 'sender-failure.json').exists()
    with (d / 'export/all-counters.csv').open(encoding='utf-8',newline='') as f:
        raw_fields=sum(1 for _ in csv.DictReader(f))
    output=read(d/'output.json')
    return dict(case=name,acceptance=a,metrics=m,resource_audit=ra,observer_rows=audit['observer_rows'],histogram_families=audit['histogram_families'],walk_rows=audit['walk_rows'],raw_fields=raw_fields,derived_rates=len(export['derived']),export_families=len(export['coverage']),simulator_seconds=r['seconds'],sender_total_seconds=sender['seconds'],baseline_seconds=base['seconds'],normalized_input_sha256=producer['normalized_plain_sha256'],config_sha256=r['config_sha256'],baseline_output_sha256=base['output_sha256'],baseline_metrics=read(REPORT.parent/base['metrics']),walker_pack=pack,measurement_stage524=output['summary']['measurement'].get('stage524'),whole_stage524=output['summary'].get('stage524'),whole_pim_perfect_pwc_walks=output['summary']['mmu'].get('pim_perfect_pwc_walks'),sender_transport_reconnects=sender['reconnects'],sender_ssh_exits=sender['ssh_exits'])
x=review_local('layer-053-warm1--pim_pwc')
save(REPORT/'twentyfirst-local-verification.json',dict(status='verified_existing_acceptance_no_reaudit',at=time.time(),case=x))
print(json.dumps({k:x[k] for k in ['case','metrics','resource_audit','histogram_families','walk_rows','raw_fields','whole_pim_perfect_pwc_walks','simulator_seconds','walker_pack']},ensure_ascii=False))
