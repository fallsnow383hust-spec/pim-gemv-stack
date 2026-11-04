"""Link two equivalent simulator builds plus the opt-in walk predictor, only in tmpfs."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

ROOT=Path(__file__).resolve().parent
PROJECT=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage537-scale-pilot-v1')
RELEASE=PROJECT/'release'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_once(text,old,new):
    if text.count(old)!=1: raise ValueError(f'non-unique source anchor: {old}')
    return text.replace(old,new)


def build(extra_prefetch=None, mmu_observer=None, pipeline_observer=None, runner_observer=None):
    cmds=subprocess.check_output(['ninja','-C',str(RELEASE),'-t','commands','pim_ooo'],text=True).splitlines()
    env=dict(os.environ,TMPDIR=str(ROOT)); receipt={}
    def compile_unit(name, transform, expected):
        argv,=[shlex.split(c) for c in cmds if ' -c ' in c and c.endswith('/'+name)]
        original=Path(argv[argv.index('-c')+1]); assert sha(original)==expected
        modified=ROOT/('variant-'+name); obj=modified.with_suffix('.o')
        modified.write_bytes(transform(original.read_bytes()))
        oldobj=argv[argv.index('-o')+1]
        for flag,target in [('-MT',obj),('-MF',obj.with_suffix('.d')),('-o',obj),('-c',modified)]: argv[argv.index(flag)+1]=str(target)
        argv[1:1]=['-iquote',str(original.parent)]
        subprocess.run(argv,cwd=RELEASE,env=env,check=True,timeout=150)
        receipt[name]=dict(original=expected,variant=sha(modified))
        return oldobj,str(obj)

    runner=ROOT/'runner.cc'; assert sha(runner)=='226bf8e107f6c8d50bd08bb5129c68510c302f4418a9e73877385b350fb9d704'
    reader=compile_unit('runner.cc',lambda _:runner_observer(runner.read_bytes()) if runner_observer else runner.read_bytes(),'e30a3743c062cc0d3b1c701d4bec0c98f131a739ef7a05912f98ac82a4147c27')
    def patch_pf(src):
        s=src.decode(); name='(policy == "walk_delta" || policy == "walk_delta_guard")'
        s=replace_once(s,'if (policy != "none" && policy != "next_page"',f'if (!{name} && policy != "none" && policy != "next_page"')
        s=replace_once(s,'void Model::observe_demand(const Request& r) {','void Model::observe_demand(const Request& r) {\n  if (prefetch_.policy == "walk_delta" || prefetch_.policy == "walk_delta_guard") return;')
        return (extra_prefetch(s) if extra_prefetch else s).encode()
    def patch_mmu(src):
        anchor='    const auto& origin = op->waiters.front().request;\n    const unsigned origin_index'
        hook='''    if ((prefetch_.policy == "walk_delta" || prefetch_.policy == "walk_delta_guard") &&
        !prefetch_stopped_ && origin.kind == Kind::Demand && origin.pim && origin.operand_role == 1) {
      static thread_local walk_delta::Predictor learner;
      const bool tight=prefetch_.policy=="walk_delta_guard" && (stlb_reserved_count_>=3 || prefetch_inflight_>=2);
      learner.observe(origin.asid,op->va >> 12,origin.instruction,prefetch_.distance,tight,
        [&](u64 va) { return candidate(origin,va); });
    }
'''
        return ('#include "walk_delta.h"\n'+replace_once(src.decode(),anchor,anchor.replace('    const unsigned origin_index',hook+'    const unsigned origin_index'))).encode()
    mmu=compile_unit('mmu.cc',mmu_observer or patch_mmu,'ddcb3d17deaa1536edca1b1197f3f024c8a44cc2aa32a0439faf0cf8fe93eebe')
    variant=[reader,mmu]
    if pipeline_observer is not None:
        variant.append(compile_unit('pim_pipeline.cc',pipeline_observer,
            '634c7ca6039555ae2eee3c3940e43e00c9f6107b318128eae2a8c8b74fc2a6d0'))
    if mmu_observer is None:
        variant.append(compile_unit('translation_prefetch.cc',patch_pf,'66d705f7b45639e36dfb25b5fbd8a68a78b7f5f4edf29b2f5367a050794ccb85'))
    line,=[s for s in cmds if ' -o pim_ooo ' in s]; assert line.startswith(': && ') and line.endswith(' && :')
    for label,changes in [('stock',[reader]),('experiment',variant)]:
        args=shlex.split(line[5:-5]); exe=ROOT/label
        for key,val in changes: args[args.index(key)]=val
        for i,arg in enumerate(args):
            if arg.startswith('-Wl,--dependency-file='): args[i]='-Wl,--dependency-file='+str(ROOT/(label+'.d'))
        args[args.index('-o')+1]=str(exe);subprocess.run(args,cwd=RELEASE,env=env,check=True,timeout=90)
        receipt[label]=sha(exe)
    (ROOT/'build.json').write_text(json.dumps(receipt,indent=2)+'\n')


if __name__=='__main__': build()
