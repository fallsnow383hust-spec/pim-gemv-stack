"""Private output-only taps, using hash-checked frozen simulation units."""
from build import build, replace_once as one

def mmu(src):
    s=src.decode()
    s=one(s,'  table_.freeze();','  pim::qd::state().accept(r,cycle_,stats_.l1_full_cycles,stats_.stlb_full_cycles);\n  table_.freeze();')
    s=one(s,'  if (op.state == state) return;', '  if (op.state == state) return;\n  pim::qd::state().transition(op,static_cast<unsigned>(op.state),cycle_,stats_.l1_full_cycles,stats_.stlb_full_cycles);')
    s=one(s,'  set_state(op, State::Done);\n}', '  set_state(op, State::Done);\n  pim::qd::state().finish(op,cycle_);\n}')
    s=one(s,'  require(service_level < 6, "invalid accounting service level");', '  pim::qd::state().memory(read,operations_,service_level,cycle_);\n  require(service_level < 6, "invalid accounting service level");')
    return ('#include "observer.h"\n'+s).encode()

def pipeline(src):
    s=one(src.decode(),'  r.retired = now_; records_.erase(r.id);', '  if(r.kind==Kind::Pim)pim::qd::state().retire(r);\n  r.retired = now_; records_.erase(r.id);')
    return ('#include "observer.h"\n'+s).encode()

def runner(src):
    s=one(src.decode(),'  cpu.initialize(); cpu.begin_phase();','  { std::ofstream ready("layout-ready"); ready << "ready\\n"; }\n  cpu.initialize(); cpu.begin_phase();')
    s=one(s,'  if (!layout_metadata.is_null()) run.summary','  if(std::getenv("QD_OBSERVE"))pim::qd::state().save();\n  if (!layout_metadata.is_null()) run.summary')
    return ('#include "observer.h"\n'+s).encode()

if __name__=='__main__':
    import subprocess,os,shutil,json
    from pathlib import Path
    root=Path(__file__).resolve().parent
    subprocess.run(['g++','-std=c++17','-O1',str(root/'observer_test.cc'),'-o',str(root/'observer-test')],check=True,timeout=120)
    fd=os.memfd_create('queue-observer-test');os.fchmod(fd,0o700)
    with (root/'observer-test').open('rb') as src,os.fdopen(os.dup(fd),'wb') as dst:shutil.copyfileobj(src,dst)
    test=root/'unit-test';test.mkdir()
    subprocess.run([f'/proc/self/fd/{fd}'],cwd=test,pass_fds=(fd,),check=True,timeout=20);os.close(fd)
    (root/'observer-tests.json').write_text(json.dumps(dict(merged_suffix_accounted_once=True,exact_stage_sum=True,checked_requests=2))+'\n')
    build(mmu_observer=mmu,pipeline_observer=pipeline,runner_observer=runner)
