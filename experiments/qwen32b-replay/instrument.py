"""Private baseline with passive observer; leave production sources unchanged."""
from build import build, replace_once as one

def mmu(src):
    s=src.decode()
    s=one(s,'  table_.freeze();','  if(pim::replay32::enabled())pim::replay32::state().demand(r,cycle_);\n  table_.freeze();')
    s=one(s,'void Model::finish(Operation& op) {','void Model::finish(Operation& op) {\n  if(pim::replay32::enabled())pim::replay32::state().finish(op,cycle_);')
    s=one(s,'  require(service_level < 6, "invalid accounting service level");','  if(pim::replay32::enabled())pim::replay32::state().pte(read,operations_,service_level);\n  require(service_level < 6, "invalid accounting service level");')
    for cache,level in [('l1_',0),('stlb_',1)]:
        for operand,count in [('*op.result',2 if level==0 else 1),('*op->result',1)]:
            old=f'{cache}.insert({operand})';assert s.count(old)==count
            s=s.replace(old,f'(pim::replay32::enabled() ? (pim::replay32::state().insert({level},{cache},{operand},cycle_), std::optional<Entry>{{}}) : {old})')
    anchor='    } else if (op.state == State::STProbe) {'
    s=one(s,anchor,anchor+'\n      if(pim::replay32::enabled())pim::replay32::state().probe(op.waiters.front().request,bool(op.result));')
    s=one(s,'  if (state == State::L1Miss)\n    for (auto& w : op.waiters)', '  if (state == State::L1Miss && pim::replay32::enabled())pim::replay32::state().miss(op);\n  if (state == State::L1Miss)\n    for (auto& w : op.waiters)')
    s=one(s,'    op->walk_started = cycle_;','    op->walk_started = cycle_;\n    if(pim::replay32::enabled())pim::replay32::state().start(*op);')
    s=one(s,'  ++cycle_;','  if(pim::replay32::enabled())pim::replay32::state().occupancy(occupancy());\n  ++cycle_;')
    return ('#include "observer.h"\n'+s).encode()

def pipeline(src):
    s=src.decode()
    a='  require(can_admit(*r) && !records_.count(r->id), "invalid admission");'
    s=one(s,a,a+'\n  if(r->kind==Kind::Pim&&pim::replay32::enabled())pim::replay32::state().admit(*r);')
    a='  r.retired = now_; records_.erase(r.id);'
    s=one(s,a,'  if(r.kind==Kind::Pim&&pim::replay32::enabled())pim::replay32::state().retire(r);\n'+a)
    return ('#include "observer.h"\n'+s).encode()

def runner(src):
    s=src.decode()
    a='  cpu.initialize(); cpu.begin_phase();'
    s=one(s,a,'  {std::ofstream f("layout-ready");f<<"ready\\n";}\n'+a)
    a='warm_partition = partition; measurement_tick = ticks; measuring = true;'
    s=one(s,a,a+'\n      if(pim::replay32::enabled())pim::replay32::state().measuring=true;')
    s=one(s,'  if (!layout_metadata.is_null()) run.summary','  if(pim::replay32::enabled())pim::replay32::state().save();\n  if (!layout_metadata.is_null()) run.summary')
    return ('#include "observer.h"\n'+s).encode()

if __name__=='__main__':
    build(mmu_observer=mmu,pipeline_observer=pipeline,runner_observer=runner)
