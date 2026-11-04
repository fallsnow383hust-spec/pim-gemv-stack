"""Output-only taps and one opt-in STLB index change in a private binary."""
from build import build, replace_once as one

def mmu(src):
    s=src.decode()
    for old,new,count in [
        ('(va >> shift) % sets_.size()', 'pim::cb::index(va >> shift,sets_.size(),pim::cb::xor_enabled() && config_.entries==1536 && config_.ways==6)',1),
        ('(entry.va >> entry.shift) % sets_.size()', 'pim::cb::index(entry.va >> entry.shift,sets_.size(),pim::cb::xor_enabled() && config_.entries==1536 && config_.ways==6)',2)]:
        assert s.count(old)==count
        s=s.replace(old,new)
    s=one(s,'  table_.freeze();','  pim::cb::state().demand(r);\n  table_.freeze();')
    s=one(s,'void Model::finish(Operation& op) {','void Model::finish(Operation& op) {\n  pim::cb::state().finish(op,cycle_);')
    s=one(s,'  require(service_level < 6, "invalid accounting service level");',
          '  pim::cb::state().pte(read,operations_,service_level);\n  require(service_level < 6, "invalid accounting service level");')
    for cache,level in [('l1_',0),('stlb_',1)]:
        for operand,count in [('*op.result',2 if level==0 else 1),('*op->result',1)]:
            old=f'{cache}.insert({operand})';assert s.count(old)==count
            s=s.replace(old,f'pim::cb::state().insert({level},{cache},{operand})')
    anchor='    } else if (op.state == State::STProbe) {'
    s=one(s,anchor,anchor+'\n      pim::cb::state().probe(op.waiters.front().request,bool(op.result));')
    return ('#include "observer.h"\n'+s).encode()

def pipeline(src):
    s=src.decode()
    s=one(s,'  require(can_admit(*r) && !records_.count(r->id), "invalid admission");',
          '  require(can_admit(*r) && !records_.count(r->id), "invalid admission");\n  if(r->kind==Kind::Pim)pim::cb::state().admit(*r);')
    s=one(s,'  r.retired = now_; records_.erase(r.id);',
          '  if(r.kind==Kind::Pim)pim::cb::state().retire(r);\n  r.retired = now_; records_.erase(r.id);')
    return ('#include "observer.h"\n'+s).encode()

def runner(src):
    s=src.decode()
    s=one(s,'  cpu.initialize(); cpu.begin_phase();',
          '  { std::ofstream ready("layout-ready"); ready << "ready\\n"; }\n  cpu.initialize(); cpu.begin_phase();')
    s=one(s,'  if (!layout_metadata.is_null()) run.summary',
          '  if(std::getenv("CB_OBSERVE"))pim::cb::state().save();\n  if (!layout_metadata.is_null()) run.summary')
    return ('#include "observer.h"\n'+s).encode()

if __name__=='__main__':
    build(mmu_observer=mmu,pipeline_observer=pipeline,runner_observer=runner)
    import subprocess
    from pathlib import Path
    root=Path(__file__).resolve().parent
    import shlex,json
    from build import RELEASE
    commands=subprocess.check_output(['ninja','-C',str(RELEASE),'-t','commands','pim_ooo'],text=True).splitlines()
    argv,=[shlex.split(c) for c in commands if ' -c ' in c and c.endswith('/mmu.cc')]
    inc=Path(argv[argv.index('-c')+1]).parent
    # Link only Cache's real production methods; unused simulator sections are
    # discarded. This checks collisions, capacity and erase under both indices.
    subprocess.run(['g++','-std=c++17','-O1','-ffunction-sections','-fdata-sections','-I',str(inc),
                    str(root/'cache_test.cc'),str(root/'variant-mmu.cc'),'-Wl,--gc-sections','-o',str(root/'cache-test')],check=True,timeout=150)
    import os,shutil
    fd=os.memfd_create('conflict-cache-test');os.fchmod(fd,0o700)
    with (root/'cache-test').open('rb') as src,os.fdopen(os.dup(fd),'wb') as dst:shutil.copyfileobj(src,dst)
    for mode in ('base','xor8'):
        subprocess.run([f'/proc/self/fd/{fd}',mode],env=dict(os.environ,CB_MODE=mode),pass_fds=(fd,),check=True,timeout=10)
    os.close(fd)
    (root/'cache-tests.json').write_text(json.dumps(dict(modes=['base','xor8'],passed=True,checks=['same-capacity conflicts','fully-associative capacity','XOR collisions','erase consistency']))+'\n')
