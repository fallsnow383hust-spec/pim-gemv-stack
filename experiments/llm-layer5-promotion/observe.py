"""One ordinary baseline plus a resident-only, original-walk-protected intervention."""
import hashlib
import os
from pathlib import Path
import struct
import build
import jobs

ROOT=Path(__file__).resolve().parent
def instrument(src):
    s=src.decode()
    one=build.replace_once
    for op,n in [('*op.result',2),('*op->result',1)]:
        anchor=f'l1_.insert({op})'
        assert s.count(anchor)==n
        s=s.replace(anchor,f'promotion::obs().insert(l1_,{op})')
    s=one(s,'  table_.freeze();','  promotion::obs().submit(r);\n  table_.freeze();')
    s=one(s,'    const unsigned role = accounting_origin(r);',
          '    promotion::obs().finish(r,w.merged,path);\n    const unsigned role = accounting_origin(r);')
    anchor='    if (waiting == State::L1Wait || waiting == State::STWait) {\n      auto& count'
    hook='''    auto& monitor=promotion::obs();
    const auto& req=op->waiters.front().request;
    const auto old_path=monitor.code(req);
    if(old_path==3 && op->result) {
      // The exact baseline independent walker must still traverse the real PTW.
      if(waiting==State::L1Wait) ++monitor.forced_l1; else ++monitor.forced_st;
      op->result.reset();
    }
    if(waiting==State::L1Wait && !op->result && (old_path==1 || old_path==5) &&
       monitor.victims.count(req.va>>12)) {
      if(auto resident=stlb_.find(req.asid,req.va)) {
        monitor.insert(l1_,*resident); op->result=*resident; ++monitor.fast;
      }
    }
'''
    s=one(s,anchor,hook+anchor)
    anchor='    if (leaders == l1_leaders_.end()) continue;\n    for (u64 leader_id'
    s=one(s,anchor,anchor.replace('    for (u64 leader_id',
          '    if (promotion::obs().code(op.waiters.front().request)==3) { ++promotion::obs().owner_merge_avoided; continue; }\n    for (u64 leader_id'))
    return ('#include "promotion.h"\n'+s).encode()

def pipeline(src):
    a='      ++c.instructions; critical->column < 0'
    return ('#include "timing.h"\n'+build.replace_once(src.decode(),a,
            '      tailtime::observer().record(r,all_translation,slowest_gap,critical->path=="walk");\n'+a)).encode()

def walker_set(p):
    arr=list(struct.iter_unpack('<QQQ',p.read_bytes()))
    assert len(set(arr))==len(arr)
    return set(arr)

def main():
    m=jobs.read(ROOT/'manifest.json'); unit,=m['order']; spec=m['cases'][unit]
    for name,sha in m['files'].items(): assert build.sha(ROOT/name)==sha
    with (ROOT/spec['file']).open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==spec['sha256']
    os.chdir(ROOT); prod,sim=m['cpus']; assert os.sched_getaffinity(0)=={prod,sim}
    jobs.snapshot();build.build(mmu_observer=instrument,pipeline_observer=pipeline)
    assert jobs.read(ROOT/'build.json')['stock']==m['stock']
    rows={}
    for mode in ('baseline','ideal'):
        os.environ['PROMOTION_CASE']=mode
        rows[mode]=jobs.run_case(m,unit,4,'off',gate=mode,overrides={'distance':4},producer_cpu=prod,simulator_cpu=sim)
        if mode=='baseline': assert rows[mode]['measurement_sha256']==spec['baseline']
    assert build.sha(ROOT/'baseline.order')==build.sha(ROOT/'ideal.order')
    base,ideal=[walker_set(ROOT/(n+'.walk')) for n in ('baseline','ideal')]
    assert len(base)==rows['baseline']['pim_walks'] and len(ideal)==rows['ideal']['pim_walks']
    assert base<=ideal,'lost original independent PIM walks'
    def signed(s):
        return hashlib.sha256(b''.join(struct.pack('<QQQ',*x) for x in sorted(s))).hexdigest()
    audit=dict(baseline=len(base),intervention=len(ideal),missing=len(base-ideal),extra=len(ideal-base),
               original_sha256=signed(base),retained_sha256=signed(base&ideal),actual_sha256=signed(ideal),
               extra_examples=sorted(ideal-base)[:6],input_order_sha256=build.sha(ROOT/'ideal.order'),
               baseline_routes_sha256=build.sha(ROOT/'routes.bin'))
    jobs.save(ROOT/'complete.json',dict(unit=unit,rows=rows,walk_audit=audit))
    for n in ['baseline.order','ideal.order','baseline.walk','ideal.walk','routes.bin']: (ROOT/n).unlink()

if __name__=='__main__': main()
