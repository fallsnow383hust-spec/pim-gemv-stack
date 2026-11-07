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
names=['layer-001-warm1--pte_llc', 'layer-011-warm1--pim_l1', 'layer-011-warm1--pim_stlb', 'layer-011-warm1--pim_pwc']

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

checked=[review_local(name) for name in names]
rows = auth_entry.windows_rows()
old = read(REPORT / 'fifth-accepted-verification.json')['windows']['rows']
old_sender = next(x for x in old if x['pid'] == 35228)
assert next(x for x in rows if x['pid'] == 35228) == old_sender
ssh = [x for x in rows if x['parent'] == 35228 and '127.0.0.1:17741' in x['command']]
assert len(ssh) == 1 and ssh[0]['affinity'] == 4
assert ssh[0]['command'] == next(x for x in old if x['parent'] == 35228)['command']
assert int(ssh[0]['creation_ticks']) > 0 and int(ssh[0]['start_ticks']) > 0
server=remote("import os,json,sys,time\nfrom pathlib import Path\np=Path(%r);sys.path.insert(0,str(p))\nfrom common import read,sha,verify_manifest,UNIT,GIB,BIN\nfrom controller import unit\nverify_manifest(p)\nu=unit();w=read(p/'activation-window.json');active=read(p/'active.json')\nassert u['ActiveState']=='active' and u['User']=='xfy'\nassert u['InvocationID']==w['invocation']=='e1bf1215bad84566bf6cbf8e6d3544f4'\nassert u['ExecMainStartTimestampMonotonic']=='2233783502720'\nassert w['deadline_utc']==1794195779.6971943 and w['start_utc']==1794022979.6971943\nassert u['ControlGroup']=='/system.slice/'+UNIT and int(u['LimitAS'])==128*GIB\nassert int(u['MainPID'])==w['controller']['pid']\nassert active['status']=='running' and active['job']=='layer-011-warm1--pte_l1d'\nids=[]\nfor saved,cpu in [(w['controller'],2),(active['simulator'],6)]:\n pid=saved['pid'];q=Path('/proc',str(pid));stat=(q/'stat').read_text().rsplit(')',1)[1].split()\n ident=dict(pid=pid,start_ticks=int(stat[19]),command=(q/'cmdline').read_bytes().replace(bytes([0]),b' ').decode(),pgid=os.getpgid(pid),sid=os.getsid(pid),cgroup=(q/'cgroup').read_text(),affinity=sorted(os.sched_getaffinity(pid)),limits=(q/'limits').read_text())\n for k in ['pid','start_ticks','command','pgid','sid','cgroup','affinity']:assert ident[k]==saved[k],(k,ident,saved)\n assert ident['affinity']==[cpu] and ident['cgroup'].strip()=='0::/system.slice/'+UNIT\n line=next(x for x in ident['limits'].splitlines() if x.startswith('Max address space'))\n assert line.split()[-3:-1]==[str(128*GIB)]*2\n swap=next(x for x in (q/'status').read_text().splitlines() if x.startswith('VmSwap:'));assert int(swap.split()[1])==0\n ident['VmSwap_kB']=0\n if cpu==6:ident['memfd_sha256']=sha(q/'exe');assert ident['memfd_sha256']==BIN\n ids.append(ident)\ncg=Path('/sys/fs/cgroup/system.slice')/UNIT\ncontrols={n:(cg/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max','memory.swap.current']}\nassert controls=={'memory.high':'max','memory.max':'max','memory.swap.max':'0','memory.swap.current':'0'}\nresources=dict(samples=0,min_available=10**20,min_disk_free=10**20,max_rss=0,max_swap=0,violations=[])\nwith (p/'resources.jsonl').open() as f:\n for line in f:\n  x=json.loads(line);resources['samples']+=1\n  resources['min_available']=min(resources['min_available'],x['available']);resources['min_disk_free']=min(resources['min_disk_free'],x['disk_free']);resources['max_rss']=max(resources['max_rss'],x['rss']);resources['max_swap']=max(resources['max_swap'],x['swap'])\n  if min(x['available'],x['disk_free'])<32*GIB or x['swap']:resources['violations'].append(x)\ncases={}\nfor name in ['layer-001-warm1--pte_llc', 'layer-011-warm1--pim_l1', 'layer-011-warm1--pim_stlb', 'layer-011-warm1--pim_pwc']:\n d=p/'runs'/name\n names=['result.json','producer.json','output.json','observer.json','metrics.json','job.json','config.json','launch.json','sha256.json','walker-pack.json','archive-location.json','transport.json']\n files={n:dict(sha256=sha(d/n),bytes=(d/n).stat().st_size) for n in names}\n assert not (d/'walk-events.bin').exists() and not (d/'walk-events.bin.gz').exists()\n launch=read(d/'launch.json');prev=Path('/proc',str(launch['pid']));exited=not prev.exists() or int((prev/'stat').read_text().rsplit(')',1)[1].split()[19])!=launch['start_ticks']\n cases[name]=dict(archive=read(d/'archive-location.json'),files=files,simulator_exited=exited,launch=launch)\nfail={n:read(p/n) for n in ['failure.json','guard-failure.json'] if (p/n).exists()}\nprint(json.dumps(dict(at=time.time(),unit=u,window=w,active=active,identities=ids,controls=controls,resources=resources,current=read(p/'resources-current.json'),accepted=read(p/'completed.json'),cases=cases,pre_case=read(p/'pre-case.json'),failure=fail)))\n" % SERVER)
assert not server['failure'] and not server['resources']['violations']
for item in checked:
 d=REPORT/'accepted'/item['case'];proof=server['cases'][item['case']]
 assert proof['archive']==item['acceptance'] and proof['simulator_exited']
 for n,value in proof['files'].items():
  if n!='archive-location.json':assert sha(d/n)==value['sha256'] and (d/n).stat().st_size==value['bytes'],(item['case'],n)
accepted=[read(f) for f in (REPORT/'accepted').glob('*/acceptance.json')]
assert len(accepted)==9 and set(server['accepted']['jobs'])=={x['job'] for x in accepted}
assert server['pre_case']['evidence']['total_with_allowance']<8*GIB
assert all(x['available']>=50*GIB for x in server['pre_case']['evidence']['samples'])
v=dict(status='verified_existing_acceptances_no_reaudit',at=time.time(),accepted=9,verified_new_jobs=names,cases=checked,server=server,windows=dict(query_succeeded=True,rows=rows))
save(REPORT/'hourly-1515-verification.json',v)
print(json.dumps(dict(status=v['status'],new_cases=[{k:x[k] for k in ['case','metrics','resource_audit','histogram_families','walk_rows','raw_fields','simulator_seconds','sender_total_seconds']} for x in checked],active=server['active']['job'],simulator=server['active']['simulator']['pid'],resources=server['resources'],budget=server['pre_case']['evidence']['total_with_allowance']),ensure_ascii=False))
