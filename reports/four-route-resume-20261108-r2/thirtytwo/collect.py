"""Collect only the new case, audit once, preserve a verified lossless walker."""
import base64
import csv
import gzip
import hashlib
import json
import shlex
from pathlib import Path
import subprocess
import sys
import time
from common import *
import audit_base


def collect(root, settings, job, trailer, deadline):
    assert time.time()<deadline
    name=job['name'];remote_dir=SERVER+'/runs/'+name
    d=root/'accepted'/name;d.mkdir(parents=True,exist_ok=False)
    names=['job.json','config.json','producer.json','output.json','observer.json','metrics.json','launch.json',
           'sha256.json','result.json','transport.json','walker-pack.json','ready-to-collect.json']
    code="""import base64,hashlib,json
from pathlib import Path
p=Path(%r);out={}
for name in %r:
 f=p/name;assert f.stat().st_size<8*1024**2;b=f.read_bytes();out[name]={'data':base64.b64encode(b).decode(),'sha256':hashlib.sha256(b).hexdigest()}
print(json.dumps(out))
"""%(remote_dir,names)
    data=remote(code)
    for name,v in data.items():
        b=base64.b64decode(v['data']);assert hashlib.sha256(b).hexdigest()==v['sha256']
        (d/name).write_bytes(b);assert sha(d/name)==v['sha256']
    producer=read(d/'producer.json')
    assert producer['status']=='complete'
    assert all(producer[k]==v for k,v in trailer.items())
    pack=read(d/'walker-pack.json')
    assert pack['gzip_bytes']<128<<20 and pack['raw_bytes']<128<<20
    code="import os,sys,shutil;from pathlib import Path;os.sched_setaffinity(0,{2});p=Path(%r);assert p.stat().st_size<128*1024**2;shutil.copyfileobj(p.open('rb'),sys.stdout.buffer,1024*1024)"%(remote_dir+'/walk-events.bin.gz')
    with (d/'walk-events.bin.gz').open('xb') as out:
        subprocess.run(SSH+['pim-server','python3 -B -c '+shlex.quote(code)],stdout=out,
                       stderr=subprocess.PIPE,check=True,timeout=180,creationflags=HIDDEN)
    assert sha(d/'walk-events.bin.gz')==pack['gzip_sha256']
    h=hashlib.sha256();size=0
    with gzip.open(d/'walk-events.bin.gz','rb') as f,(d/'walk-events.bin').open('xb') as out:
        while b:=f.read(1<<20):
            assert time.time()<deadline
            size+=len(b);assert size<=pack['raw_bytes'];h.update(b);out.write(b)
    assert size==pack['raw_bytes'] and h.hexdigest()==pack['raw_sha256']
    chosen=dict(settings,jobs=read(root/'jobs.json'),_oracle_cases=list(CASES),_expected_simulator_sha256=BIN)
    chosen['config']=config(settings,job['case'])
    assert_oracle(read(d/'output.json'),job['case'])
    audit=audit_base.audit(d,chosen)
    assert time.time()<deadline
    save(d/'independent-audit.json',audit)
    with (d/'observer-counts.csv').open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(('gemv_invocation','reduction_round','role',*audit_base.COUNT_NAMES))
        for row in read(d/'observer.json')['rows']:w.writerow((*row['key'],*row['counts']))
    coverage=dict(audit_base.OBSERVER_COVERAGE)
    coverage['paired_effect']=dict(state='paired_64GiB_oracle_only',evidence='paired-result.json',limit='No numerical certification, whole-model or 32GiB speedup claim.')
    if job['case']=='baseline':coverage['paired_effect']=dict(state='baseline_only',limit='No paired speedup or numerical certification')
    save(d/'observer-coverage.json',coverage)
    subprocess.run([sys.executable,'-B','-X','utf8',str(root/'collect_metrics.py'),str(d/'output.json'),str(d/'export')],check=True,timeout=60,creationflags=HIDDEN)
    baseline=read(root/'baseline-index.json')[job['baseline']]
    if job['case']=='baseline':
        paired=dict(baseline=job['baseline'],case='baseline',cycles=audit['metrics']['cycles'],layout_sha256=LAYOUT,output_sha256=sha(d/'output.json'))
        save(d/'paired-result.json',paired)
    else:
        cycles=audit['metrics']['cycles'];bcycles=baseline['cycles']
        paired=dict(baseline=job['baseline'],case=job['case'],baseline_cycles=bcycles,oracle_cycles=cycles,
                    speedup=bcycles/cycles,cycle_reduction_fraction=1-cycles/bcycles,layout_sha256=LAYOUT,
                    baseline_output_sha256=baseline['output_sha256'],oracle_output_sha256=sha(d/'output.json'))
        save(d/'paired-result.json',paired)
    # Read the task's resource log once per completion, filtering only this case.
    resources=remote("""import json
from pathlib import Path
p=Path(%r);r=json.loads((p/'runs'/%r/'result.json').read_text());rows=[]
with (p/'resources.jsonl').open() as f:
 for line in f:
  x=json.loads(line)
  if r['started_utc']-1<=x['at']<=r['ended_utc']+1:rows.append(x)
print(json.dumps(rows))
"""%(SERVER,job['name']))
    assert resources and all(x['available']>=32*GIB and x['swap']==0 and x['disk_free']>=32*GIB for x in resources)
    save(d/'resources.json',resources)
    save(d/'resource-audit.json',dict(status='passed_sampled_resources',samples=len(resources),
         min_available=min(x['available'] for x in resources),max_task_rss=max(x['rss'] for x in resources),
         min_disk_free=min(x['disk_free'] for x in resources),max_swap=max(x['swap'] for x in resources)))
    # Only remove the local raw duplicate after independent audit and lossless hash.
    raw=d/'walk-events.bin'
    assert raw.resolve().parent==d.resolve() and sha(raw)==pack['raw_sha256']
    raw.unlink()
    a=dict(status='accepted',job=job['name'],at=time.time(),walker_gzip_sha256=pack['gzip_sha256'],
           walker_raw_sha256=pack['raw_sha256'],walker_gzip_bytes=pack['gzip_bytes'],
           archive_local_path=str(d/'walk-events.bin.gz'),audit_sha256=sha(d/'independent-audit.json'),paired=paired)
    save(d/'acceptance.json',a)
    receipt=remote("""import json
from pathlib import Path
root=Path(%r);p=root/'acceptance';p.mkdir(exist_ok=True);value=%r;f=p/(value['job']+'.json')
with f.open('x') as out:json.dump(value,out)
print(json.dumps({'stored':json.loads(f.read_text())==value}))
"""%(SERVER,a))
    assert receipt['stored']
    return a
