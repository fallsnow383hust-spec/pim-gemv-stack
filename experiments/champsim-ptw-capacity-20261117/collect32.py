"""Retrieve checked metrics and bounded compressed raw results from the registered 32B run."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time

from ptw_capacity import CASES, CONTROL, metrics, require

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
REPORT=REPO/'reports/champsim-ptw-capacity-20261117'
PREVIOUS=REPO/'reports/pim-four-compute-oracles-20261117/formal'
ROOT='/tmp/pim-ptw-capacity-32b-20261117'


def fetch(identity,cmd):
    args=['ssh','-T','-i',str(identity),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
          '-o','ConnectTimeout=12','pim-server',cmd]
    return subprocess.check_output(args,timeout=60)


def read_remote(identity,name):
    path=shlex.quote(ROOT+'/'+name)
    return json.loads(fetch(identity,f'if test -f {path}; then cat {path}; else echo null; fi'))


def publish(path,data):
    tmp=path.with_suffix(path.suffix+'.writing')
    tmp.write_bytes(data)
    for i in range(12):
        try:
            os.replace(tmp,path)
            return
        except PermissionError:
            if i==11:raise
            time.sleep(.25)


def update(identity):
    controls=json.loads((HERE/'controls32.json').read_bytes())
    REPORT.mkdir(exist_ok=True,parents=True)
    rawdir=REPORT/'raw'
    rawdir.mkdir(exist_ok=True)
    short=REPORT/'short32.json'
    if not short.exists():
        doc=read_remote(identity,'short.json')
        if doc:publish(short,(json.dumps(doc,indent=2)+'\n').encode())
    state=read_remote(identity,'state.json') or {}
    campaign=read_remote(identity,'campaign.json') or {}
    rows={}
    for key,r in campaign.get('accepted',{}).items():
        window,variant=key.split('/')
        require(window in controls and variant in CASES,'unknown accepted window/variant')
        require(r['input_sha256']==controls[window]['input_sha256'] and r['control_sha256']==controls[window]['output_sha256'],
                'wrong reference index')
        attempt=r['attempt'].split('/')
        require(attempt[:3]==['attempts',window,variant] and len(attempt)==4 and re.fullmatch(r'[0-9]+',attempt[3]),
                'unexpected attempt directory')
        target=rawdir/(window+'--'+variant+'.json.gz')
        if not target.exists():
            compressed=fetch(identity,shlex.join(['gzip','-n','-c','--',ROOT+'/'+r['attempt']+'/output.json']))
            require(len(compressed)<=2<<20,'oversize compressed evidence')
            plain=gzip.decompress(compressed)
            require(len(plain)<=8<<20 and hashlib.sha256(plain).hexdigest()==r['output_sha256'],'server output SHA256 mismatch')
            publish(target,compressed)
        sbytes=gzip.decompress(target.read_bytes())
        require(hashlib.sha256(sbytes).hexdigest()==r['output_sha256'],'local evidence changed')
        previous=(PREVIOUS/window/CONTROL/'output.json').read_bytes().replace(b'\r\n',b'\n')
        require(hashlib.sha256(previous).hexdigest()==r['control_sha256'],'previous output SHA256 mismatch')
        result=metrics(json.loads(sbytes)['summary'],json.loads(previous)['summary'],variant)
        require(result==r['metrics'],'independent capacity/ROI check differs')
        rows[key]=dict(window=window,case=variant,time=r['time'],result=result,config_sha256=r['config_sha256'],
                       input_sha256=r['input_sha256'],output_sha256=r['output_sha256'],control_sha256=r['control_sha256'])
    if rows:
        summary=dict(accepted=len(rows),planned=len(controls)*len(CASES),rows=rows)
        if len(rows)==summary['planned']:
            control=sum(v['weight']*v['cycles'] for v in controls.values())
            totals={v:sum(c['weight']*rows[w+'/'+v]['result']['cycles'] for w,c in controls.items()) for v in CASES}
            summary.update(weighted_control_cycles=control,weighted_cycles=totals,
                           speedup_vs_mshr_release={v:control/t for v,t in totals.items()})
        encoded=(json.dumps(summary,indent=2)+'\n').encode()
        dest=REPORT/'formal32.json'
        if not dest.exists() or dest.read_bytes()!=encoded:publish(dest,encoded)
    print(json.dumps(dict(status=state.get('status'),case=state.get('case'),window=state.get('window'),accepted=len(rows))),flush=True)
    return state.get('status') in ('completed','failed')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--identity',required=True,type=Path)
    p.add_argument('--follow',action='store_true')
    a=p.parse_args()
    while True:
        try:
            if update(a.identity) or not a.follow:break
        except (subprocess.SubprocessError,OSError):
            if not a.follow:raise
        time.sleep(60)
