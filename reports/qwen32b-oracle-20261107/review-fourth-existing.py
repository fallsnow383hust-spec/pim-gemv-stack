"""Read existing receipts and live identities only; never run a case or audit."""
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPORT, SERVER, BIN, LAYOUT, GIB, read, save, sha, pin, remote, verify_manifest
import auth_entry

pin()
verify_manifest(REPORT)
name = 'layer-001-warm1--pte_l1d'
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
rows = auth_entry.windows_rows()
old = read(REPORT / 'third-accepted-verification.json')['windows']['rows']
old_sender = next(x for x in old if x['pid'] == 35228)
assert next(x for x in rows if x['pid'] == 35228) == old_sender
ssh = [x for x in rows if x['parent'] == 35228 and '127.0.0.1:17741' in x['command']]
assert len(ssh) == 1 and ssh[0]['affinity'] == 4
assert ssh[0]['command'] == next(x for x in old if x['parent'] == 35228)['command']
assert int(ssh[0]['creation_ticks']) > 0 and int(ssh[0]['start_ticks']) > 0
server = remote('''import os,json,sys,time
from pathlib import Path
p=Path(%r);sys.path.insert(0,str(p))
from common import read,sha,verify_manifest,UNIT,GIB,BIN
from controller import unit
verify_manifest(p)
u=unit();w=read(p/'activation-window.json');active=read(p/'active.json')
assert u['ActiveState']=='active' and u['User']=='xfy'
assert u['InvocationID']==w['invocation']=='e1bf1215bad84566bf6cbf8e6d3544f4'
assert u['ExecMainStartTimestampMonotonic']=='2233783502720'
assert w['deadline_utc']==1794195779.6971943 and w['start_utc']==1794022979.6971943
assert u['ControlGroup']=='/system.slice/'+UNIT and int(u['LimitAS'])==128*GIB
assert int(u['MainPID'])==w['controller']['pid']
assert active['status']=='running' and active['job']=='layer-001-warm1--pte_l2'
ids=[]
for saved,cpu in [(w['controller'],2),(active['simulator'],6)]:
 pid=saved['pid'];q=Path('/proc',str(pid));stat=(q/'stat').read_text().rsplit(')',1)[1].split()
 ident=dict(pid=pid,start_ticks=int(stat[19]),command=(q/'cmdline').read_bytes().replace(bytes([0]),b' ').decode(),pgid=os.getpgid(pid),sid=os.getsid(pid),cgroup=(q/'cgroup').read_text(),affinity=sorted(os.sched_getaffinity(pid)),limits=(q/'limits').read_text())
 for k in ['pid','start_ticks','command','pgid','sid','cgroup','affinity']:assert ident[k]==saved[k],(k,ident,saved)
 assert ident['affinity']==[cpu] and ident['cgroup'].strip()=='0::/system.slice/'+UNIT
 line=next(x for x in ident['limits'].splitlines() if x.startswith('Max address space'))
 assert line.split()[-3:-1]==[str(128*GIB)]*2
 swap=next(x for x in (q/'status').read_text().splitlines() if x.startswith('VmSwap:'));assert int(swap.split()[1])==0
 ident['VmSwap_kB']=0
 if cpu==6:ident['memfd_sha256']=sha(q/'exe');assert ident['memfd_sha256']==BIN
 ids.append(ident)
cg=Path('/sys/fs/cgroup/system.slice')/UNIT
controls={n:(cg/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max','memory.swap.current']}
assert controls=={'memory.high':'max','memory.max':'max','memory.swap.max':'0','memory.swap.current':'0'}
resources=dict(samples=0,min_available=10**20,min_disk_free=10**20,max_rss=0,max_swap=0,violations=[])
with (p/'resources.jsonl').open() as f:
 for line in f:
  x=json.loads(line);resources['samples']+=1
  resources['min_available']=min(resources['min_available'],x['available']);resources['min_disk_free']=min(resources['min_disk_free'],x['disk_free']);resources['max_rss']=max(resources['max_rss'],x['rss']);resources['max_swap']=max(resources['max_swap'],x['swap'])
  if min(x['available'],x['disk_free'])<32*GIB or x['swap']:resources['violations'].append(x)
d=p/'runs'/'layer-001-warm1--pte_l1d'
names=['result.json','producer.json','output.json','observer.json','metrics.json','job.json','config.json','launch.json','sha256.json','walker-pack.json','archive-location.json','transport.json']
files={n:dict(sha256=sha(d/n),bytes=(d/n).stat().st_size) for n in names}
assert not (d/'walk-events.bin').exists() and not (d/'walk-events.bin.gz').exists()
prev=Path('/proc/4005006');exited=not prev.exists() or int((prev/'stat').read_text().rsplit(')',1)[1].split()[19])!=223875139
fail={n:read(p/n) for n in ['failure.json','guard-failure.json'] if (p/n).exists()}
print(json.dumps(dict(at=time.time(),unit=u,window=w,active=active,identities=ids,controls=controls,resources=resources,current=read(p/'resources-current.json'),accepted=read(p/'completed.json'),archive=read(d/'archive-location.json'),case_files=files,previous_simulator_exited=exited,pre_case=read(p/'pre-case.json'),failure=fail)))
''' % SERVER)
assert not server['failure'] and not server['resources']['violations']
assert server['archive'] == a and server['previous_simulator_exited']
for n, v in server['case_files'].items():
    if n != 'archive-location.json':
        assert sha(d / n) == v['sha256'] and (d / n).stat().st_size == v['bytes'], n
accepted = [read(f) for f in (REPORT / 'accepted').glob('*/acceptance.json')]
assert set(server['accepted']['jobs']) == {x['job'] for x in accepted} and len(accepted) == 4
assert server['pre_case']['evidence']['total_with_allowance'] < 8 * GIB
assert all(x['available'] >= 50 * GIB for x in server['pre_case']['evidence']['samples'])
with (d / 'export/all-counters.csv').open(encoding='utf-8', newline='') as f:
    raw_fields = sum(1 for _ in csv.DictReader(f))
v = dict(status='verified_existing_acceptance_no_reaudit',at=time.time(),case=name,acceptance=a,metrics=m,resource_audit=ra,observer_rows=audit['observer_rows'],histogram_families=audit['histogram_families'],walk_rows=audit['walk_rows'],export_families=len(export['coverage']),raw_fields=raw_fields,derived_rates=len(export['derived']),simulator_seconds=r['seconds'],sender_total_seconds=sender['seconds'],baseline_seconds=base['seconds'],server=server,windows=dict(query_succeeded=True,rows=rows),sender_transport_reconnects=sender['reconnects'],sender_ssh_exits=sender['ssh_exits'])
save(REPORT / 'fourth-accepted-verification.json',v)
print(json.dumps({k:v[k] for k in ['status','metrics','resource_audit','observer_rows','histogram_families','walk_rows','raw_fields','derived_rates','export_families','simulator_seconds','sender_total_seconds']},ensure_ascii=False))
print(json.dumps(dict(active=server['active'],windows=rows,resources=server['resources'],budget=server['pre_case']['evidence']['total_with_allowance']),ensure_ascii=False))
