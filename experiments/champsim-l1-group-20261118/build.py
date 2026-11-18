"""Rebuild all 31 objects against the same patched headers and validate both mechanism switches."""
import os
import shutil
import subprocess
from pathlib import Path
from group_profiles import (BASE_BINARY,BINARY,CASES,FROZEN,GATE,PARENT,PIPE,ROOT,check,configs,load,matched,
                            reference,sha,verify)
from ram_workspace import enter,save,timestamp

def build():
    enter("pim-l1-group-build-20261118")
    old=FROZEN/"build"
    check(sha(PARENT/"pim_ooo")==BASE_BINARY and load(PARENT/"build.json")["binary_sha256"]==BASE_BINARY,
          "uncapped matched binary")
    check(sha(PIPE)=="a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3","pipeline")
    for case in CASES:
        off,on=configs(case)
        on.write_bytes(off.read_bytes()+b"l1_stride_compression 1\n")
    local=ROOT/"build"; local.mkdir(exist_ok=True)
    src=local/"source"
    shutil.copytree(old/"source",src,dirs_exist_ok=True)
    shutil.copyfile(PARENT/"source/mmu/neighborhood.cc",src/"mmu/neighborhood.cc")
    shutil.copytree(ROOT/"overlay",src,dirs_exist_ok=True)
    shutil.copyfile(old/"module_decl.inc",local/"module_decl.inc")
    manifest=load(FROZEN/"experiments/champsim-itlb-4level-20261113/core-sha256.json")
    stock=Path.home()/"projects/ChampSim"
    refs=[ROOT/"core",PARENT/"qualified-core",stock,
          Path.home()/"projects/pim-gemv-stack-stage512-20260927/stage532-champsim-layout-v1-source/champsim_patch"]
    core=local/"core"
    sources="ooo_cpu register_allocator operable chrono bandwidth address extent channel cache cache_stats core_stats modules dram_controller dram_stats vmem".split()
    required=[n for n in manifest if n.startswith(("inc/","prefetcher/no/","replacement/lru/"))]
    for n in required+["src/"+s+".cc" for s in sources]:
        path=next((p/n for p in refs if (p/n).is_file() and sha(p/n)==manifest[n]),None)
        check(path is not None,"unmatched frozen core dependency "+n)
        dst=core/n;dst.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(path,dst)
    flags=["c++","-std=c++17","-O1","-DNDEBUG","-DCHAMPSIM_PIM_STAGE3","-DPIM_PAGE_TABLE_LEVELS=4",
           "-DFMT_HEADER_ONLY",'-DPIM_VMEM_CC_SHA256="'+manifest["src/vmem.cc"]+'"',
           '-DPIM_VMEM_H_SHA256="'+manifest["inc/vmem.h"]+'"']
    flags+=["-I"+str(p) for p in (core/"inc",src/"mmu",core/"prefetcher/no",core/"replacement/lru",
                    stock/"vcpkg_installed/x64-linux/include",src/"champsim_stage3",local)]
    sim="bounded_pim bounded_tests physical_layout layout_tests runner tests oracle_tests amx_tests wide_trace_tests pim_pipeline shared_hierarchy".split()
    files=[src/"champsim_stage3"/(s+".cc") for s in sim]+[src/"mmu"/(s+".cc") for s in ("mmu","neighborhood","translation_prefetch")]
    files += [core/"src"/(s+".cc") for s in sources]+[core/"prefetcher/no/no.cc",core/"replacement/lru/lru.cc"]
    check(len(files)==31,"incomplete object manifest")
    objects=[]
    for source in files:
        obj=local/(source.stem+".o")
        subprocess.run([*flags,"-c",source,"-o",obj],check=True)
        objects.append(obj)
    subprocess.run(["c++",*objects,"-lz","-llzma","-o",BINARY],check=True)
    test=ROOT/"group_test"
    subprocess.run([*flags,ROOT/"group_test.cc",local/"mmu.o",local/"neighborhood.o",
                    local/"translation_prefetch.o","-o",test],check=True)
    exercise=subprocess.check_output([test],text=True).strip().splitlines()
    env=dict(os.environ,LD_PRELOAD="/usr/lib/x86_64-linux-gnu/libjemalloc.so.2",
             MALLOC_CONF="narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0")
    gates={}
    for case in CASES:
        states={}
        off,on=configs(case)
        for label,binary,cfg in (("old",PARENT/"pim_ooo",off),("off",BINARY,off),("on",BINARY,on)):
            path=ROOT/("short-"+case+"-"+label+".json")
            with path.with_suffix(".log").open("w") as log:
                subprocess.run([binary,PIPE,cfg,GATE,path],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
            states[label]=load(path)["summary"]
        check(states["old"]==states["off"],"feature-off statistics changed "+case)
        verify(states["on"],case); matched(states["on"],states["off"])
        check(states["on"]["measurement"]["retired"]==15872 and states["on"]["measurement"]["warmup_instructions"]==512,
              "short regression ROI")
        gates[case]=dict(control=reference(case),off_cycles=states["off"]["measurement"]["cycles"],
                         on_cycles=states["on"]["measurement"]["cycles"],stats=states["on"]["mmu"]["l1_stride_compression"],
                         peaks=states["on"]["mmu"]["l1_stride_peaks"],config_sha256=sha(on),feature_off_equal=True)
    save(ROOT/"build.json",dict(status="passed",time=timestamp(),binary_sha256=sha(BINARY),reference_binary=BASE_BINARY,
         object_sha256={p.name:sha(p) for p in objects},overlay_sha256={str(p.relative_to(ROOT/"overlay")):sha(p)
         for p in (ROOT/"overlay").rglob("*") if p.is_file()},fixture=exercise,short=gates,short_input_sha256=sha(GATE)))

if __name__=="__main__":
    build()
