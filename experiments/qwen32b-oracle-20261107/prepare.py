"""Prepare a new Oracle-only namespace, never starts a service or reads big inputs."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from common import *

SOURCE = Path(__file__).resolve().parent
OLD = REPO / 'reports/qwen32b-replay-20261104'


def replace(s, a, b):
    assert s.count(a) == 1, (a, s.count(a))
    return s.replace(a, b)


def render():
    old = REPO / 'experiments/qwen32b-replay'
    s = (old/'controller.py').read_text('utf-8')
    s = replace(s, "cg.name=='pim-qwen32b-replay-20261104.service'", 'cg.name=='+repr(UNIT))
    s = replace(s, 'def resource_sample():\n', "def resource_sample():\n    if (ROOT/'abort-request.json').exists():raise RuntimeError('sender requested failure close: '+str(read(ROOT/'abort-request.json')))\n")
    s = replace(s, 'if time.time()>=END or available', 'if time.monotonic()>=END_MONO or available')
    s = replace(s, "not identity['command'].startswith('taskset')", "identity['command'] and not identity['command'].startswith('taskset')")
    s = replace(s, "assert identity['affinity']==[6];save(d/'launch.json',identity)", "assert identity['affinity']==[6] and f'/proc/self/fd/{fd}' in identity['command'];identity['limits']=Path('/proc',str(sim.pid),'limits').read_text();identity['memfd_sha256']=sha(Path('/proc',str(sim.pid),'exe'));save(d/'launch.json',identity)")
    s = replace(s, "            conn.sendall(b'READY\\n')\n", '')
    begin = s.index('                    f=conn.makefile')
    end = s.index("                    assert trailer['emitted']", begin)
    s = s[:begin] + '''                    trailer={}
                    def consume(payload):
                        nonlocal total,wire
                        if payload[:1]==b'D':
                            data=payload[1:];wire+=len(data)
                            while data:
                                b=z.decompress(data,1024*1024);data=z.unconsumed_tail
                                if b:h.update(b);total+=len(b);sim.stdin.write(b)
                        else:
                            assert payload[:1]==b'E' and z.eof and not z.unused_data
                            trailer.update(json.loads(payload[1:]))
                            assert trailer['plain_bytes']==total and trailer['normalized_plain_sha256']==h.hexdigest()
                    conn.run(consume)
''' + s[end:]
    s = replace(s, 'if errors or STOP.is_set():', 'if errors or STOP.is_set() or time.monotonic()-started>=7200:')
    s = replace(s, "validate(output,settings,job,'baseline')", "validate(output,settings,job,job['case'])")
    s = replace(s, ";obs=read(d/'observer.json')", ";__import__('common').assert_oracle(output,job['case']);obs=read(d/'observer.json')")
    s = replace(s, "        conn.sendall((json.dumps(dict(status='validated',job=name,seconds=time.monotonic()-started))+'\\n').encode())", "        # The completed result is fetched over a separate checked SSH command.")
    # Prevent an accidental direct invocation of the historical dated main.
    s = s[:s.index('def main():')]
    s += '\nEND_MONO=0.0\n'
    gate = (old/'gate.py').read_text('utf-8')
    gate = replace(gate, 'if avail<32*2**30 or sw or time.monotonic()-started>300:', "if avail<32*2**30 or sw or time.monotonic()-started>300 or __import__('replay_base').STOP.is_set():")
    audit = (old/'audit_completed.py').read_text('utf-8')
    prefix = audit.index('sys.path[:0]')
    audit = audit[:prefix] + audit[audit.index('from validate_case import validate',prefix):]
    audit = replace(audit, "job['case'] == 'baseline'", "job['case'] in settings['_oracle_cases']")
    audit = replace(audit, "validate(output, settings, job, 'baseline')", "validate(output, settings, job, job['case'])")
    audit = replace(audit, 'One baseline ROI with its frozen warmup; not a whole-model result.', 'One paired Oracle ROI with frozen warmup; not a whole-model result.')
    audit = replace(audit, 'No paired optimization speedup or numerical certification is inferred.', 'Only the matching frozen 64 GiB baseline is a valid comparison; no numerical certification is inferred.')
    return {'replay_base.py':s.encode(), 'gate_base.py':gate.encode(), 'audit_base.py':audit.encode()}


PROBE = r'''
import json,os,subprocess,time
from pathlib import Path
base=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
mem={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()}
cpus=[]
for line in subprocess.check_output(['lscpu','-p=CPU,CORE,SOCKET,ONLINE'],text=True).splitlines():
 if not line.startswith('#'):cpus.append(line.split(','))
walkers={}
for root in ['qwen32b-replay-20261104-v1','qwen32b-replay-20261104-cont1','qwen32b-replay-20261104-cont2','qwen32b-replay-final-20261105-v1','qwen32b-replay-retry-20261106-v1']:
 for f in (base/root/'runs').glob('*/walk-events.bin'):walkers[str(f)]=f.stat().st_size
units={}
for name in ['pim-qwen32b-replay-20261104.service','pim-qwen32b-replay-cont1-20261104.service','pim-qwen32b-replay-cont2-20261104.service','pim-qwen32b-final-20261105.service','pim-qwen32b-retry-20261106.service','pim-qwen32b-oracle-20261107.service']:
 p=subprocess.run(['systemctl','show',name,'-p','LoadState','-p','ActiveState','-p','MainPID'],capture_output=True,text=True)
 units[name]=dict(s.split('=',1) for s in p.stdout.splitlines() if '=' in s)
 assert units[name]['MainPID']=='0' and units[name]['ActiveState']=='inactive'
processes=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  args=(p/'cmdline').read_bytes().split(b'\0');cg=(p/'cgroup').read_text()
  if any(b'qwen32b-' in x and x.startswith(str(base).encode()) for x in args) or 'pim-qwen32b-' in cg:
   processes.append(dict(pid=int(p.name),command=b' '.join(args).decode(),cgroup=cg))
 except (FileNotFoundError,ProcessLookupError,PermissionError):pass
assert not processes,processes
for proto in ('tcp','tcp6'):
 for line in Path('/proc/net',proto).read_text().splitlines()[1:]:
  c=line.split();assert not(c[3]=='0A' and int(c[1].split(':')[1],16)==17741)
v=os.statvfs(base)
print(json.dumps(dict(at=time.time(),mem_total=mem['MemTotal'],available=mem['MemAvailable'],disk_free=v.f_bavail*v.f_frsize,
 cpus=cpus,physical_cores=len({(c[1],c[2]) for c in cpus}),logical_cpus=len(cpus),units=units,processes=processes,walkers=walkers)))
'''


def local():
    assert not REPORT.exists(), 'inspect existing preparation; never overwrite an attempted batch'
    pin()
    probe = remote(PROBE)
    assert probe['available'] >= 50*GIB and probe['disk_free'] >= 32*GIB
    settings = read(OLD/'settings.json')
    for p in settings['local_parts']:
        s = Path(p['path']).stat()
        assert s.st_size == p['size'] and s.st_mtime_ns == p['mtime_ns']
    settings['expected_layout_sha256'] = LAYOUT
    oldjobs = {j['name']:j for j in read(OLD/'jobs.json')}
    final = read(REPO/'reports/qwen32b-replay-continuation-20261104/FINAL_RESULTS.json')
    baselines, jobs, seconds = {}, [], {1:0, 4:0}
    for row in final['rows']:
        if row['pim_instructions'] == 0:
            continue
        name = row['job']; audit = REPO/'reports'/row['audit']
        assert read(audit)['status'] == 'passed'
        result = read(audit.parent/'result.json')
        assert result['status'] == 'validated' and row['layout_sha256'] == LAYOUT
        original_job=read(audit.parent/'job.json')
        assert original_job==oldjobs[name]
        producer=read(audit.parent/'producer.json')
        baselines[name] = dict(row, audit_sha256=sha(audit), seconds=result['seconds'], job=original_job,
                              normalized_plain_sha256=producer['normalized_plain_sha256'])
        seconds[row['warmup_layers']] += result['seconds'] * 6
    assert len(baselines) == 11
    for name,b in sorted(baselines.items(),key=lambda x:(x[1]['warmup_layers'],x[1]['job']['begin'])):
        for case in CASES:
            j = copy.deepcopy(b['job'])
            j.update(name=name+'--'+case, baseline=name, case=case)
            jobs.append(j)
    local_walkers = {}
    for folder in ['qwen32b-replay-20261104','qwen32b-replay-continuation-20261104','qwen32b-replay-finalcase-20261104','qwen32b-replay-final-20261105','qwen32b-replay-retry-20261106']:
        for f in (REPO/'reports'/folder/'accepted').glob('*/walk-events.bin'):
            local_walkers[str(f)] = f.stat().st_size
    budget = dict(base_input_bytes=6573679297, local_old_walker_bytes=sum(local_walkers.values()),
                  local_old_walkers=local_walkers, server_old_walkers=probe['walkers'], per_case_and_reserve_bytes=768<<20)
    total = budget['base_input_bytes'] + budget['local_old_walker_bytes'] + sum(probe['walkers'].values()) + (768<<20)
    assert total < 8*GIB
    REPORT.mkdir()
    (REPORT/'.gitignore').write_text('replay-session.key\nwalk-events.bin*\n*.log\n',encoding='utf-8')
    (REPORT/'.gitattributes').write_text('* -text\n',encoding='utf-8')
    for name,value in [('settings.json',settings),('jobs.json',jobs),('baseline-index.json',baselines),
                       ('budget.json',budget),('host-readiness.json',probe),
                       ('estimate.json',dict(runs=66,warm1_seconds=seconds[1],warm4_seconds=seconds[4],
                                             sequential_hours=sum(seconds.values())/3600,expected_elapsed_hours=[30,36],
                                             parallelism=1,total_budget_with_reserve=total))]:
        save(REPORT/name,value)
    files = render()
    for name in ['common.py','transport.py','controller.py','start_service.py','send.py','collect.py','auth_entry.py']:
        files[name] = (SOURCE/name).read_bytes()
    for name,source in [('send_base.py','experiments/qwen32b-replay/send.py'),
                        ('stream_native.py','experiments/stage541-layer-sampling/stream_native.py'),
                        ('receive_stream.py','experiments/qwen32b-capture/receive_stream.py'),
                        ('validate_case.py','experiments/stage541-layer-sampling/validate_case.py'),
                        ('collect_metrics.py','experiments/qwen32b-replay-metrics/collect_metrics.py'),
                        ('contract.json','experiments/qwen32b-replay-metrics/contract.json')]:
        files[name] = (REPO/source).read_bytes()
    sender=files['send_base.py'].decode('utf-8')
    begin=sender.index('sys.path[:0]')
    sender=sender[:begin]+sender[sender.index('from stream_native',begin):]
    sender=sender[:sender.index('def send(')]
    files['send_base.py']=sender.encode()
    chunk=files['receive_stream.py'].decode('utf-8')
    chunk="import io\nfrom pathlib import Path\n\n"+chunk[chunk.index('class ChunkReader'):chunk.index('class Sink')]
    files['receive_stream.py']=chunk.encode()
    files['gate.json'] = (OLD/'gate.json').read_bytes()
    files['build.json'] = (OLD/'launch-evidence/build.json').read_bytes()
    for name,data in files.items():
        if name.endswith('.py'):compile(data,name,'exec')
        (REPORT/name).write_bytes(data)
    hashes = {n:sha(REPORT/n) for n in [*files,'settings.json','jobs.json','baseline-index.json','budget.json']}
    save(REPORT/'manifest.json',dict(unit=UNIT,server=SERVER,cases=CASES,jobs=66,parallelism=1,files=hashes,
                                   binary=BIN,stock=STOCK,span_seconds=SPAN,case_seconds=CASE_SECONDS,
                                   expected_layout_sha256=LAYOUT,prepared_at=time.time()))
    print(json.dumps(dict(status='prepared_local_only',jobs=66,estimate_hours=sum(seconds.values())/3600,budget=total)))


if __name__ == '__main__':
    local()
