"""Build a logging-only MMU object and run the paired observations on CPU6."""
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

from measure import ARCHIVE, ROOT, read, sample, save, sha

PROJECT = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage537-scale-pilot-v1')
BASE_SOURCE = 'ddcb3d17deaa1536edca1b1197f3f024c8a44cc2aa32a0439faf0cf8fe93eebe'
ANCHOR = '    const auto& r = w.request;\n    const unsigned role = accounting_origin(r);'
# One-based dynamic instruction IDs. Keep all PIM translations for exactly the
# first 16384 mixed instructions of the measured layer, including hits and merges.
TAP = '''    if (r.pim && r.kind == Kind::Demand && r.instruction > 4307759 && r.instruction <= 4324143) {
      auto n = [](u64 a) { return static_cast<unsigned long long>(a); };
      std::fprintf(stderr, "PIMTRACE,%llu,%llu,%llu,%u,%llu,%llu,%llu,%llu,%llu,%llu,%llu,%u,%s,%llu\\n",
        n(r.instruction), n(r.tag), n(r.pc), r.operand_role, n(r.va >> 12), n(w.submitted),
        n(w.l1_missed), n(w.downstream_joined), n(cycle_), n(w.l1_capacity_wait), n(op.id),
        static_cast<unsigned>(w.merged), op.path.c_str(), n(op.walk_started));
    }'''


def build():
    release = PROJECT/'release'
    commands = subprocess.check_output(['ninja','-C',str(release),'-t','commands','pim_ooo'],text=True).splitlines()
    compile_cmd, = [shlex.split(c) for c in commands if ' -c ' in c and c.endswith('/mmu.cc')]
    original = Path(compile_cmd[compile_cmd.index('-c')+1]); assert sha(original)==BASE_SOURCE
    source=original.read_text(); assert source.count(ANCHOR)==1
    observer=ROOT/'observed-mmu.cc'
    observer.write_text('#include <cstdio>\n'+source.replace(ANCHOR,ANCHOR.replace('    const unsigned role',TAP+'\n    const unsigned role')))
    old_object=compile_cmd[compile_cmd.index('-o')+1]
    for key,value in [('-MT','mmu-observed.o'),('-MF',str(ROOT/'mmu-observed.d')),('-o',str(ROOT/'mmu-observed.o')),('-c',str(observer))]:
        compile_cmd[compile_cmd.index(key)+1]=value
    compile_cmd[1:1]=['-iquote',str(original.parent)]
    link_line, = [x for x in commands if ' -o pim_ooo ' in x]
    assert link_line.startswith(': && ') and link_line.endswith(' && :')
    link=shlex.split(link_line[5:-5]); assert link.count(old_object)==1 and link.count('CMakeFiles/pim_ooo.dir/runner.cc.o')==1
    link[link.index(old_object)]=str(ROOT/'mmu-observed.o')
    link[link.index('CMakeFiles/pim_ooo.dir/runner.cc.o')]=str(ARCHIVE/'runner.o')
    for i,arg in enumerate(link):
        if arg.startswith('-Wl,--dependency-file='): link[i]='-Wl,--dependency-file='+str(ROOT/'observer-link.d')
    link[link.index('-o')+1]=str(ROOT/'observer')
    with (ROOT/'build.log').open('w') as out:
        for cmd in (compile_cmd,link):
            sample();subprocess.run(cmd,cwd=release,env=dict(os.environ,TMPDIR=str(ROOT)),stdout=out,stderr=subprocess.STDOUT,timeout=120,check=True)
    save(ROOT/'observer-build.json',dict(sha256=sha(ROOT/'observer'),original_mmu_sha256=BASE_SOURCE,
         changed_mmu_sha256=sha(observer),runner_object_sha256=sha(ARCHIVE/'runner.o'),window=[4307760,4324143]))


def main():
    deadline=time.monotonic()+3650
    while not (ROOT/'frozen-16/result.json').exists():
        sample();assert time.monotonic()<deadline,'waiting for existing frozen replay'; time.sleep(3)
    assert read(ROOT/'frozen-16/result.json')['status']=='passed'
    build()
    for slots in (4,1088,16):
        sample(); subprocess.run([sys.executable,'-B',str(ROOT/'measure.py'),str(slots),'observer'],check=True)
        if slots==16:
            control=read(ROOT/'frozen-16/output.json')['summary']; tapped=read(ROOT/'observer-16/output.json')['summary']
            assert tapped['measurement']==control['measurement'] and tapped['cycles']==control['cycles'],'16-entry observer changed replay'
    save(ROOT/'complete.json',dict(observer_baseline_exact=True,observer_16_exact=True))


if __name__=='__main__': main()
