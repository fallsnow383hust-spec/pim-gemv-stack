"""Build a separate 72B runner by replacing only the host layout-initialization object."""
import json
import os
from pathlib import Path
import subprocess
from server_capture import ROOT, sha, need, save, GIB

FROZEN=Path('/dev/shm/pim-four-compute-full64-20261116-side-01a1e3e8')
BUILD=FROZEN/'build'
BASE=FROZEN/'configs/champsim_pipeline_4level_itlb_4compute.json'
CFG=FROZEN/'configs/champsim_mmu_4level_itlb_8_16.cfg'
GATE=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/neighborhood-speedup-20261111-v1/gate.jsonl.gz')
CORE=Path('/home/xfy/projects/ChampSim')
VHASH={'CC':'318f763b38b8e0cd66282528ad595e99442a1caf8514839f929d62cbd8277343',
       'H':'c1495a28eb6bcbfec259c0ff1326f8fdb66ad4d58cae6037f2fec997505e73ff'}
PIPE=ROOT/'pipeline-256g.json'
BIN=ROOT/'pim_ooo_72b'
COMBO=ROOT/'mshr-release.cfg'


def configure():
    need(sha(BUILD/'pim_ooo')=='a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85','frozen runner')
    need(sha(BASE)=='a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3' and
         sha(CFG)=='e735ed60986786bd5f84ac43433960ed7fd2dcda777df72f96891ce604f164a0','frozen configuration')
    profile=json.loads(BASE.read_bytes())
    mem=profile['memory_hierarchy']
    need(mem['rows']==65536,'32B DRAM geometry')
    mem['rows']*=4
    save(PIPE,profile)
    lines=dict(line.split() for line in CFG.read_text().splitlines() if line.strip())
    lines.update(l1_mshrs='1088',stlb_mshrs='1088',pwc_leaf_wait_release='1')
    COMBO.write_text(''.join(f'{k} {v}\n' for k,v in lines.items()))
    need(sha(COMBO)=='16dc6aac95d19d5791714b71db1f5daf0a393da5175355e99ae5bdb8a527197d','wrong Oracle')


def main():
    need(Path.cwd()==ROOT,'wrong build directory')
    configure()
    runner=BUILD/'source/champsim_stage3'
    need(sha(runner/'physical_layout.cc')=='9aac8bba4f2934d0ac05fba13d5b38acc37e7a82d4c796e394aef75e8420f074','unexpected layout source')
    need(sha(CORE/'src/vmem.cc')==VHASH['CC'] and sha(CORE/'inc/vmem.h')==VHASH['H'],'wrong VirtualMemory')
    include=[CORE/'inc',BUILD/'source/mmu',CORE/'prefetcher/no',CORE/'replacement/lru',
             CORE/'vcpkg_installed/x64-linux/include',runner,BUILD]
    flags=['-std=c++17','-O1','-DNDEBUG','-DCHAMPSIM_PIM_STAGE3','-DPIM_PAGE_TABLE_LEVELS=4','-DFMT_HEADER_ONLY']
    flags.extend(f'-DPIM_VMEM_{k}_SHA256="{v}"' for k,v in VHASH.items())
    obj=ROOT/'stream_layout.o'
    subprocess.run(['c++',*flags,*['-I'+str(p) for p in include],'-c',str(ROOT/'stream_layout.cc'),'-o',str(obj)],check=True)
    frozen=sorted(p for p in BUILD.glob('*.o') if p.stem!='physical_layout')
    need(len(frozen)==30,'unexpected frozen object set')
    subprocess.run(['c++',*map(str,frozen),str(obj),'-lz','-llzma','-o',str(BIN)],check=True)
    # Compare all statistics and mapping hashes for the same real short trace.
    env={**os.environ,'LD_PRELOAD':'/usr/lib/x86_64-linux-gnu/libjemalloc.so.2',
         'MALLOC_CONF':'narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0'}
    gates=[]
    for profile,mmu,expected in [(BASE,CFG,64),(PIPE,CFG,256),(PIPE,COMBO,256)]:
        ref=None
        for label,binfile in [('frozen',BUILD/'pim_ooo'),('streaming',BIN)]:
            stem='gate-'+str(expected)+'g-'+mmu.stem+'-'+label
            output=ROOT/(stem+'.json')
            with (ROOT/(stem+'.log')).open('w') as log:
                subprocess.run([str(binfile),str(profile),str(mmu),str(GATE),str(output)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
            summary=json.loads(output.read_bytes())['summary']
            layout=summary['physical_layout']
            need(summary['status']=='passed' and layout['dram_bytes']==expected*GIB and
                 summary['measurement']['retired']==15872 and summary['instruction_translation']['requests']>0,'invalid gate')
            if ref is None:ref=summary
            else:
                need(ref==summary,'short-trace statistics or physical mapping changed')
                gates.append(dict(dram_gib=expected,mmu=mmu.name,retired=summary['measurement']['retired'],
                            cycles=summary['measurement']['cycles'],layout_sha256=layout['layout_sha256']))
    save(ROOT/'replay-gates.json',dict(status='passed',binary_sha256=sha(BIN),pipeline_sha256=sha(PIPE),
         source_sha256=sha(ROOT/'stream_layout.cc'),frozen_objects={p.name:sha(p) for p in frozen},
         original_sha256=sha(BUILD/'pim_ooo'),gates=gates,formal_72b_results=0))


if __name__=='__main__':main()
