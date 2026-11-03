"""Opt-in changes to the pinned native source, compiled only in this experiment."""
from build import build, replace_once as one


def runner(src):
    s=src.decode()
    start=s.index('    const auto layout = make_physical_layout')
    stop=s.index('    layout_metadata = layout.metadata;',start)+len('    layout_metadata = layout.metadata;')
    s=s[:start]+'    layout_metadata = install_paired(*cpu.pim_backend,std::move(mappings),hierarchy->layout_memory().size().count());'+s[stop:]
    s=one(s,'#include "physical_layout.h"','#include "physical_layout.h"\n#include "paired_layout.h"\n#include "walks.h"')
    s=one(s,'  if (!layout_metadata.is_null()) run.summary', '  pim::paired::state().save();\n  if (!layout_metadata.is_null()) run.summary')
    return s.encode()


def mmu(src):
    s=src.decode()
    s=one(s,'e.shift == 12 && canonical(e.va) && base(e.va,12) == e.va && base(e.pa,12) == e.pa',
          '(e.shift==12 || e.shift==21) && canonical(e.va) && base(e.va,e.shift)==e.va && base(e.pa,e.shift)==e.pa')
    s=one(s,'  std::array<Descriptor,4> values{};\n  for (unsigned i=0;i<4;++i)',
          '  const unsigned depth=e.shift==21?3:4;\n  std::array<Descriptor,4> values{};\n  for (unsigned i=0;i<depth;++i)')
    s=one(s,'i==3 ? Descriptor{true,true,e.pa,12,','i+1==depth ? Descriptor{true,true,e.pa,e.shift,')
    s=one(s,'for(unsigned i=0;i<4;++i)entries_', 'for(unsigned i=0;i<depth;++i)entries_')
    anchor='  if (descriptor.leaf) {\n    adjacent(op, address, descriptor);'
    s=one(s,anchor,'''  if (descriptor.leaf) {
    pim::paired::check((descriptor.shift==12 && op.level==1) || (descriptor.shift==21 && op.level==2));
    ++pim::paired::state().terminal[descriptor.shift==21];
    adjacent(op, address, descriptor);''')
    for expr,count in [('*op.result',2),('*op->result',1)]:
        anchor='l1_.insert('+expr+')'
        assert s.count(anchor)==count
        s=s.replace(anchor,'pim::paired::state().insert(l1_,'+expr+')')
    anchor='    if (waiting == State::L1Wait || waiting == State::STWait) {\n      auto& count'
    s=one(s,anchor,'''    auto& obs=pim::paired::state();
    const auto& req=op->waiters.front().request;
    if(obs.owner(req)) {
      if(op->result) { if(waiting==State::L1Wait) ++obs.forced_l1; else ++obs.forced_st; op->result.reset(); }
    } else if(waiting==State::L1Wait && !op->result && obs.eligible(req)) {
      if(auto hit=stlb_.find(req.asid,req.va)) {
        pim::paired::check(obs.victims.count(pim::paired::leaf_key(hit->va,hit->shift)));
        obs.insert(l1_,*hit); op->result=*hit; ++obs.fast;
      }
    }
'''+anchor)
    anchor='    if (leaders == l1_leaders_.end()) continue;'
    s=one(s,anchor,anchor+'\n    if(pim::paired::state().owner(op.waiters.front().request)) { ++pim::paired::state().avoided; continue; }')
    anchor='    const unsigned role = accounting_origin(r);'
    s=one(s,anchor,'    if(path==3 && !w.merged) pim::paired::state().walk(r);\n'+anchor)
    return ('#include "walks.h"\n'+s).encode()


def pipeline(src):
    s=one(src.decode(),'  r.retired = now_; records_.erase(r.id);',
          '  if(r.kind==Kind::Pim) pim::paired::state().retire(r);\n  r.retired = now_; records_.erase(r.id);')
    return ('#include "walks.h"\n'+s).encode()


if __name__=='__main__':
    build(runner_observer=runner,mmu_observer=mmu,pipeline_observer=pipeline)
