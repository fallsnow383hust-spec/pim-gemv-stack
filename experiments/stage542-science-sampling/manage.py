"""Explicit preparation, one-time launch, read-only collection and validation."""
import base64
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from policy import make_plan, CASES

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
REPORT = REPO/'reports/stage542-science-sampling'
ROOT = '/dev/shm/pim-stage542-science-20261030-v1'
PRIOR = REPO/'reports/latpc-science-full-pages-20261029/snapshots/20261030-0805/evidence'
LOADS = ('atax-2048x3072', 'bicg-2048x3072', 'gesummv-2048', 'gesummv-4096')


def call(code, payload=None):
    command = "python3 -B -c 'exec(bytes.fromhex(\""+code.encode().hex()+"\"))'"
    p = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
        '-o', 'ServerAliveInterval=15', '-i', 'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server',
        'pim-server', command], input=json.dumps(payload or {}).encode(), capture_output=True, timeout=60)
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors='replace'))
    return json.loads(p.stdout)


def save(p, value):
    p = Path(p)
    t = p.with_suffix(p.suffix+'.tmp')
    t.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)+'\n', encoding='utf-8')
    t.replace(p)


def prepare():
    dst = REPORT/'prepared'
    dst.mkdir(parents=True, exist_ok=False)
    (dst/'layouts').mkdir()
    shutil.copyfile(REPO/'experiments/stage541-layer-sampling/validate_case.py', HERE/'validate_case.py')
    template = json.loads((PRIOR/'baseline-template.json').read_text())
    template['simulation'] = dict(max_cycles=2000000000, summary_only=True)
    template['scope'] = 'Stage542 complete scientific iteration sampling calibration'
    for i, load in enumerate(LOADS):
        contracts = {}
        hashes = {}
        for kind, suffix in [('pilot', 'pilot'), ('capture', 'full')]:
            d = PRIOR/'runs'/(load+'-'+suffix+'-baseline')
            raw = (d/'input-contract.json').read_bytes()
            contracts[kind] = json.loads(raw)
            hashes[kind] = hashlib.sha256(raw).hexdigest()
            assert contracts[kind]['capture_validation']['status'] == 'passed'
            shutil.copyfile(PRIOR/'layouts'/(load+'-'+kind+'.json'), dst/'layouts'/(load+'-'+kind+'.json'))
        old = json.loads((PRIOR/'runs'/(load+'-pilot-baseline')/'output.json').read_text())['summary']
        settings = dict(model=load, producer_cpu=[9, 10, 11, 12][i], sim_cpu=[4, 5, 7, 8][i],
            contracts=contracts, contract_sha256=hashes, config=template,
            plan=make_plan(contracts['capture']), gate_expected=dict(measurement=old['measurement'], cycles=old['cycles']),
            mmu='/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage536-smollm17-pilot-v1/smollm2-17b/mmu.cfg',
            mmu_sha256='2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2')
        save(dst/(load+'.json'), settings)
    campaign = dict(workloads=list(LOADS), formal_cases=176, gates=4, workers=4,
        source='existing validated native scientific captures; no fresh acquisition claimed',
        new_work='fresh full references and complete-iteration sampling comparisons',
        limitations=['Current calibration sizes 2048/4096; not enlarged-matrix results.',
            'Full captured matrices, CPU code, VAs and global physical layout preserved.',
            'Same model/unit/warmup baseline only; no average of speedups or walk means.'],
        limits=dict(science_rss_ram_gib=2, combined_with_stage541_gib=8, available_memory_gib=32,
            science_ram_mib=128, process_as_gib=4, process_swap_bytes=0, persistent_server_new_bytes=0,
            case_seconds=7200, gate_seconds=900, queue_hours=36))
    save(dst/'campaign.json', campaign)
    save(REPORT/'POLICY.json', {load:json.loads((dst/(load+'.json')).read_text())['plan'] for load in LOADS})
    print(json.dumps(campaign))


def deploy():
    files = {}
    for p in (REPORT/'prepared').rglob('*'):
        if p.is_file():
            files[p.relative_to(REPORT/'prepared').as_posix()] = base64.b64encode(p.read_bytes()).decode()
    for name in ('controller.py', 'policy.py', 'stream_mixed.py', 'validate_case.py'):
        files[name] = base64.b64encode((HERE/name).read_bytes()).decode()
    result = call(r'''
import base64,hashlib,json,os,subprocess,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-stage542-science-20261030-v1');x=json.load(sys.stdin)
assert not r.exists(), 'refuse duplicate campaign'
available=next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))
assert available>=34*1024**3
cores=[4,5,7,8,9,10,11,12]
physical=[]
for c in cores:
 p=Path(f'/sys/devices/system/cpu/cpu{c}/topology')
 pair=(int((p/'physical_package_id').read_text()),int((p/'core_id').read_text()))
 assert pair not in physical;physical.append(pair)
 assert not set(map(int,(p/'thread_siblings_list').read_text().strip().split(','))) & {2,6,14,15,30,34,42,43}
assert sum(len(base64.b64decode(v)) for v in x.values())<16*1024**2
r.mkdir()
hashes={}
for name,encoded in x.items():
 p=(r/name).resolve();assert p.is_relative_to(r)
 p.parent.mkdir(parents=True,exist_ok=True);raw=base64.b64decode(encoded);p.write_bytes(raw)
 hashes[name]=hashlib.sha256(raw).hexdigest()
with (r/'controller.log').open('xb') as log:
 p=subprocess.Popen(['python3','-B',str(r/'controller.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,cwd=r,start_new_session=True)
for _ in range(100):
 st=Path(f'/proc/{p.pid}/stat').read_text().split(') ',1)[1].split()
 cmd=Path(f'/proc/{p.pid}/cmdline').read_bytes().replace(b'\0',b' ').decode()
 if cmd.split()==['python3','-B',str(r/'controller.py')]:break
 time.sleep(.01)
assert cmd.split()==['python3','-B',str(r/'controller.py')]
ident=dict(pid=p.pid,start_ticks=int(st[19]),pgid=int(st[2]),sid=int(st[3]),command=cmd)
out=dict(identity=ident,source_files=hashes,time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
(r/'launch.json').write_text(json.dumps(out)+'\n')
print(json.dumps(out))
''', files)
    save(REPORT/'launch.json', result)
    print(json.dumps(result))


def collect():
    state = call(r'''
from pathlib import Path
import json,sys
r=Path('/dev/shm/pim-stage542-science-20261030-v1');sys.path.insert(0,str(r))
from controller import identity
s=json.loads((r/'state.json').read_text());launch=json.loads((r/'launch.json').read_text())
out=dict(state=s,resources=json.loads((r/'resources-current.json').read_text()),live={},files=[])
expected={'controller':launch['identity']}
for load,a in s['active'].items():
 for role,i in a['processes'].items():expected[load+'/'+role]=i
for label,i in expected.items():
 try:now=identity(i['pid']);out['live'][label]=dict(expected=i,actual=now,matches=now==i)
 except FileNotFoundError:out['live'][label]=dict(expected=i,actual=None,matches=False)
paths=[r/n for n in ('state.json','resources-current.json','resources.jsonl','launch.json','controller.log','resource-failure.json') if (r/n).exists()]
for row in s['completed']:
 paths+=list((r/'runs'/row['label']).iterdir())
for d in (r/'runs').iterdir():
 if (d/'result.json').exists():paths+=list(d.iterdir())
for p in dict.fromkeys(paths):
 if p.is_file():
  st=p.stat();assert st.st_size<32*1024**2
  out['files'].append(dict(path=str(p.relative_to(r)),bytes=st.st_size,mtime_ns=st.st_mtime_ns))
print(json.dumps(out))
''')
    dst = REPORT/'evidence'
    dst.mkdir(exist_ok=True)
    mp = REPORT/'mirror-manifest.json'
    manifest = json.loads(mp.read_text()) if mp.exists() else {}
    wanted = [x for x in state['files'] if manifest.get(x['path'], {}).get('mtime_ns') != x['mtime_ns']]
    batches=[]
    batch=[]
    size=0
    for item in wanted:
        if batch and size+item['bytes']>24*1024**2:
            batches.append(batch);batch=[];size=0
        batch.append(item);size+=item['bytes']
    if batch:batches.append(batch)
    for batch in batches:
        fetched = call(r'''
from pathlib import Path
import base64,hashlib,json,sys
r=Path('/dev/shm/pim-stage542-science-20261030-v1').resolve();x=json.load(sys.stdin)
out={};total=0
for rel in x['paths']:
 p=(r/rel).resolve();assert p.is_relative_to(r) and p.stat().st_size<32*1024**2
 raw=p.read_bytes();total+=len(raw);assert total<48*1024**2
 out[rel]=dict(data=base64.b64encode(raw).decode(),sha256=hashlib.sha256(raw).hexdigest())
print(json.dumps(out))
''', dict(paths=[item['path'] for item in batch]))
        for item in batch:
            received=fetched[item['path']]
            raw = base64.b64decode(received['data'])
            assert hashlib.sha256(raw).hexdigest() == received['sha256']
            p = dst/item['path'];p.parent.mkdir(parents=True, exist_ok=True)
            t = p.with_suffix(p.suffix+'.tmp');t.write_bytes(raw);t.replace(p)
            manifest[item['path']] = dict(item, sha256=received['sha256'])
    save(mp, manifest)
    from validate_case import validate
    rows = []
    for item in state['state']['completed']:
        f = dst/'runs'/item['label'];result=json.loads((f/'result.json').read_text())
        assert hashlib.sha256((f/'result.json').read_bytes()).hexdigest()==item['result_sha256']
        output=json.loads((f/'output.json').read_text());producer=json.loads((f/'producer.json').read_text())
        assert hashlib.sha256((f/'output.json').read_bytes()).hexdigest()==result['output_sha256']
        assert hashlib.sha256((f/'producer.json').read_bytes()).hexdigest()==result['producer_sha256']
        assert hashlib.sha256((f/'config.json').read_bytes()).hexdigest()==result['config_sha256']
        settings=json.loads((REPORT/'prepared'/(result['model']+'.json')).read_text())
        assert result['input_contract_sha256']==settings['contract_sha256'][result['job']['kind']]
        derived=validate(output,settings['contracts'][result['job']['kind']],result['job'],result['case'])
        derived['warmup_iterations']=result['job']['warmup_iterations'];assert derived==result['metrics']
        assert producer['job']==result['job'] and result['all_children_reaped']
        rows.append(dict(derived,label=item['label'],gate=item['gate'],stream_sha256=producer['stream_sha256']))
    for row in rows:
        base=next((b for b in rows if (b['model'],b['unit'],b['warmup_iterations'],b['case'])==(row['model'],row['unit'],row['warmup_iterations'],'baseline')),None)
        if base:
            for k in ('stream_sha256','layout_sha256','retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
                assert row[k]==base[k], ('pair mismatch',row['label'],k)
            row['cycle_reduction']=1-row['cycles']/base['cycles'];row['speedup']=base['cycles']/row['cycles']
    estimates=[]
    additive=['cycles','independent_pim_walks','walk_cycles','merged_pim_waiters','merged_pim_walk_path']+[f'pim_{l}_{k}' for l in ('l1','stlb') for k in ('tag_misses','effective_misses')]
    for model in LOADS:
        plan=json.loads((REPORT/'prepared'/(model+'.json')).read_text())['plan']
        for warm in (1,4):
            for case in CASES:
                parts=[]
                for u in plan['units']:
                    row=next((r for r in rows if (r['model'],r['unit'],r['warmup_iterations'],r['case'])==(model,u['name'],warm,case)),None)
                    if row is None:break
                    parts.append((u,row))
                if len(parts)!=5:continue
                e=dict(model=model,warmup_iterations=warm,case=case,retired=plan['full_retired'])
                for k in additive:e[k]=sum(u['expansion_factor']*r[k] for u,r in parts)
                e['ipc']=e['retired']/e['cycles'];e['mean_walk_cycles']=e['walk_cycles']/e['independent_pim_walks'] if e['independent_pim_walks'] else None
                for level in ('l1','stlb'):
                    for kind in ('tag_misses','effective_misses'):
                        k=f'pim_{level}_{kind}';e[k+'_mpki']=1000*e[k]/e['retired']
                ref=next(r for r in rows if r['model']==model and r['unit']=='full' and r['case']==case)
                e['cycle_relative_error']=e['cycles']/ref['cycles']-1
                e['cycle_gate']=abs(e['cycle_relative_error'])<=.02
                for k in ('pim_l1_tag_misses_mpki','pim_stlb_tag_misses_mpki','mean_walk_cycles'):
                    e[k+'_relative_error']=e[k]/ref[k]-1 if ref[k] else None
                if case=='baseline':
                    e['mpki_gate']=all(abs(e[k+'_relative_error'])<=.05 if ref[k] else e[k]==0 for k in ('pim_l1_tag_misses_mpki','pim_stlb_tag_misses_mpki'))
                    e['walk_gate']=abs(e['mean_walk_cycles_relative_error'])<=.1 if ref['mean_walk_cycles'] else e['mean_walk_cycles'] is None
                estimates.append(e)
    for e in estimates:
        base=next((x for x in estimates if (x['model'],x['warmup_iterations'],x['case'])==(e['model'],e['warmup_iterations'],'baseline')),None)
        if base:
            e['cycle_reduction']=1-e['cycles']/base['cycles']
            ref=next(r for r in rows if r['model']==e['model'] and r['unit']=='full' and r['case']==e['case'])
            e['reduction_error_pp']=100*(e['cycle_reduction']-ref['cycle_reduction'])
            e['reduction_gate']=abs(e['reduction_error_pp']/100)<=min(.005,max(.0005,.2*abs(ref['cycle_reduction'])))
    resource_samples=[json.loads(line) for line in (dst/'resources.jsonl').read_text().splitlines()]
    for s in resource_samples:
        assert s['available_memory_bytes']>=32*1024**3
        assert s['science_rss_bytes']+s['ram_bytes']<2*1024**3
        assert s['combined_rss_ram']<8*1024**3 and s['ram_bytes']<128*1024**2
        assert all(p.get('VmSwap',0)==0 and p.get('VmSize',0)<4*1024**3 for p in s['processes'].values())
    resource_validation=dict(samples=len(resource_samples),all_passed=True,
        min_available_gib=min(s['available_memory_bytes'] for s in resource_samples)/1024**3,
        max_science_rss_ram_gib=max(s['science_rss_bytes']+s['ram_bytes'] for s in resource_samples)/1024**3,
        max_combined_gib=max(s['combined_rss_ram'] for s in resource_samples)/1024**3)
    validation=dict(rows=rows,estimates=estimates,resource_validation=resource_validation,
        formal_validated=sum(not x['gate'] for x in rows),gates_validated=sum(x['gate'] for x in rows))
    save(REPORT/'validation.json',validation)
    state.pop('files');state['formal_validated']=validation['formal_validated'];state['gates_validated']=validation['gates_validated'];state['observed_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    save(REPORT/'CHECKPOINT.json',state)
    print(json.dumps(dict(status=state['state']['status'],active=list(state['state']['active']),formal=state['formal_validated'],gates=state['gates_validated'],estimates=len(estimates))))


if __name__=='__main__':
    {'prepare':prepare,'deploy':deploy,'collect':collect}[sys.argv[1]]()
