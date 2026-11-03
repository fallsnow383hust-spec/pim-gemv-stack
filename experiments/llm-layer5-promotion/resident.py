"""Continuous promotion of every eligible live victim; reuse the original walker witness."""
import hashlib,os,struct,zlib
from pathlib import Path
import build,jobs,observe
ROOT=Path(__file__).resolve().parent

def instrument(src):
    text=build.replace_once(observe.instrument(src).decode(),'#include "promotion.h"','#include "resident.h"')
    a='''    if(waiting==State::L1Wait && !op->result && (old_path==1 || old_path==5) &&
       monitor.victims.count(req.va>>12)) {
      if(auto resident=stlb_.find(req.asid,req.va)) {
        monitor.insert(l1_,*resident); op->result=*resident; ++monitor.fast;
      }
    }'''
    b='''    if(waiting==State::L1Wait && !op->result && old_path==1) {
      if(!monitor.victims.count(req.va>>12)) monitor.reason[req.tag]=0;
      else if(auto resident=stlb_.find(req.asid,req.va)) {
        monitor.insert(l1_,*resident); op->result=*resident; ++monitor.fast;
      } else monitor.reason[req.tag]=1;
    }'''
    return build.replace_once(text,a,b).encode()

def main():
    os.chdir(ROOT);m=jobs.read(ROOT/'manifest.json');unit,=m['order']; spec=m['cases'][unit];prod,sim=m['cpus']
    for n,h in m['files'].items():assert build.sha(ROOT/n)==h
    with (ROOT/spec['file']).open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==spec['sha256']
    assert os.sched_getaffinity(0)=={prod,sim}
    with (ROOT/'walks.local.z').open('rb') as f:
        n,=struct.unpack('<Q',f.read(8));(ROOT/'baseline.walk').write_bytes(zlib.decompress(f.read(n)))
    prior=jobs.read(ROOT/'reference.json')
    base=observe.walker_set(ROOT/'baseline.walk')
    def signed(s):return hashlib.sha256(b''.join(struct.pack('<QQQ',*x) for x in sorted(s))).hexdigest()
    assert signed(base)==prior['walk_audit']['original_sha256']
    jobs.snapshot();build.build(mmu_observer=instrument,pipeline_observer=observe.pipeline)
    assert jobs.read(ROOT/'build.json')['stock']==m['stock']
    r=jobs.run_case(m,unit,4,'off',gate='ideal',overrides={'distance':4},producer_cpu=prod,simulator_cpu=sim)
    actual=observe.walker_set(ROOT/'ideal.walk');assert base<=actual and r['pim_walks']==len(actual)
    order=build.sha(ROOT/'ideal.order');assert order==prior['walk_audit']['input_order_sha256']
    w=dict(baseline=len(base),intervention=len(actual),missing=0,extra=len(actual-base),original_sha256=signed(base),
           retained_sha256=signed(base&actual),actual_sha256=signed(actual),extra_examples=sorted(actual-base)[:6],
           input_order_sha256=order,baseline_routes_sha256=prior['walk_audit']['baseline_routes_sha256'])
    jobs.save(ROOT/'complete.json',dict(unit=unit,rows={'ideal':r},walk_audit=w))
    # Retain independent walker file in task tmpfs until collection and local audit.
if __name__=='__main__':main()
