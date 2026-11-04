"""Compose previously validated hooks; do not edit the project's frozen sources."""
from build import build, replace_once as one


def mmu(src):
    s=src.decode()
    for old,new,count in [
        ('(va >> shift) % sets_.size()', 'pim::fullobs::index(va >> shift,sets_.size(),pim::fullobs::xor_enabled() && config_.entries==1536 && config_.ways==6)',1),
        ('(entry.va >> entry.shift) % sets_.size()', 'pim::fullobs::index(entry.va >> entry.shift,sets_.size(),pim::fullobs::xor_enabled() && config_.entries==1536 && config_.ways==6)',2)]:
        assert s.count(old)==count;s=s.replace(old,new)
    s=one(s,'  table_.freeze();','  if(pim::fullobs::queues())pim::qd::state().accept(r,cycle_,stats_.l1_full_cycles,stats_.stlb_full_cycles);\n  table_.freeze();')
    s=one(s,'  if (op.state == state) return;', '  if (op.state == state) return;\n  if(pim::fullobs::queues())pim::qd::state().transition(op,static_cast<unsigned>(op.state),cycle_,stats_.l1_full_cycles,stats_.stlb_full_cycles);')
    s=one(s,'  set_state(op, State::Done);\n}', '  set_state(op, State::Done);\n  if(pim::fullobs::queues())pim::qd::state().finish(op,cycle_);\n}')
    s=one(s,'  require(service_level < 6, "invalid accounting service level");', '  if(pim::fullobs::queues())pim::qd::state().memory(read,operations_,service_level,cycle_);\n  require(service_level < 6, "invalid accounting service level");')
    return ('#include "full_observer.h"\n'+s).encode()


def pipeline(src):
    s=one(src.decode(),'  r.retired = now_; records_.erase(r.id);', '  if(r.kind==Kind::Pim)pim::fullobs::retire(r);\n  r.retired = now_; records_.erase(r.id);')
    return ('#include "full_observer.h"\n'+s).encode()


def runner(src):
    s=one(src.decode(),'  cpu.initialize(); cpu.begin_phase();','  { std::ofstream ready("layout-ready"); ready << "ready\\n"; }\n  cpu.initialize(); cpu.begin_phase();')
    s=one(s,'  if (!layout_metadata.is_null()) run.summary','  pim::fullobs::save();\n  if (!layout_metadata.is_null()) run.summary')
    return ('#include "full_observer.h"\n'+s).encode()


def classic(source):
    recognized='(policy == "markov_top1" || policy == "ghb_pcdc")'
    source=one(source,'if (!(policy == "walk_delta"','if (!'+recognized+' && !(policy == "walk_delta"')
    anchor='  const u64 vpn = r.va >> 12;\n  if (prefetch_.policy == "next_page")'
    hook='''  const u64 vpn = r.va >> 12;
  if (prefetch_.policy == "markov_top1" || prefetch_.policy == "ghb_pcdc") {
    static thread_local classic::Predictor classic_predictor;
    const auto prediction = classic_predictor.observe(prefetch_.policy == "markov_top1",
        r.asid, r.pc, vpn, r.instruction);
    if (prediction) candidate(r, *prediction << 12);
    return;
  }
  if (prefetch_.policy == "next_page")'''
    return '#include "classic.h"\n'+one(source,anchor,hook)


if __name__=='__main__':
    build(extra_prefetch=classic,mmu_observer=mmu,pipeline_observer=pipeline,runner_observer=runner)
