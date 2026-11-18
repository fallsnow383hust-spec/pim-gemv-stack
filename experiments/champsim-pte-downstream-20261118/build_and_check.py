"""Build the three affected objects, link the frozen simulator, and exercise both capacity modes."""
import hashlib
import os
import subprocess
from pathlib import Path

from profiles import (ALLOC_ENV, BINARY, BUILD, CASES, FROZEN, GATE, OLD_BINARY_SHA, ROOT,
                      check, config_paths, read, sha, verify_summary, write_configs)
from ram_workspace import enter, save, timestamp

CORE = Path.home() / "projects/ChampSim"
ORIGINAL = {"mmu/mmu.cc":"5baf1dcd828c4882acf971f7d27e1993d16e9915d301c0bf36d13f4ad90aa3c1",
            "mmu/neighborhood.cc":"567471233116892683dec1b838a2a959196a00f6e12aeea0d5a9a386bdc546fe",
            "champsim_stage3/runner.cc":"3ce048058189243cf57cf7fb95340647172c0d6daa990f71b43850428089fe13"}

def run():
    enter("pim-pte-downstream-build-20261118")
    check(sha(BUILD/"pim_ooo") == OLD_BINARY_SHA, "frozen runner differs")
    frozen = BUILD/"source"
    src = ROOT/"source"
    for name, expected in ORIGINAL.items():
        check(hashlib.sha256((frozen/name).read_bytes().replace(b"\r\n",b"\n")).hexdigest() == expected,
              "source mismatch " + name)
    write_configs()
    # Use the original runner's patched CPU and cache types at every quoted include.
    # All headers are copied from hash-matching source files, including their subdirectories.
    manifest = read(FROZEN/"experiments/champsim-itlb-4level-20261113/core-sha256.json")
    project = Path.home()/"projects/pim-gemv-stack-stage512-20260927"
    roots = [ROOT/"header-supplement", project/"stage532-champsim-layout-v1-source/champsim_patch",
             project/"stage531-pwc-corrected-v1-source/champsim_patch", CORE.with_name("ChampSim-pim-stage510"),
             CORE.with_name("ChampSim-pim-stage57"), CORE]
    qualified = ROOT/"qualified-core"
    for name, digest in manifest.items():
        if not name.startswith("inc/"):
            continue
        source = next((d/name for d in roots if (d/name).is_file() and sha(d/name) == digest), None)
        check(source is not None, "missing frozen header "+name)
        target = qualified/name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(source.read_bytes())
    dirs = [src/"mmu", qualified/"inc", frozen/"mmu", CORE/"prefetcher/no", CORE/"replacement/lru",
            CORE/"vcpkg_installed/x64-linux/include", frozen/"champsim_stage3", BUILD]
    flags = ["c++","-std=c++17","-O1","-DNDEBUG","-DCHAMPSIM_PIM_STAGE3","-DPIM_PAGE_TABLE_LEVELS=4",
             "-DFMT_HEADER_ONLY",
             '-DPIM_VMEM_CC_SHA256="318f763b38b8e0cd66282528ad595e99442a1caf8514839f929d62cbd8277343"',
             '-DPIM_VMEM_H_SHA256="c1495a28eb6bcbfec259c0ff1326f8fdb66ad4d58cae6037f2fec997505e73ff"']
    flags.extend("-I"+str(d) for d in dirs)
    replacements = {}
    for name in ORIGINAL:
        obj = ROOT/(Path(name).stem+".o")
        subprocess.run([*flags,"-c",src/name,"-o",obj],check=True)
        replacements[obj.name] = obj
    objects = sorted(BUILD.glob("*.o"))
    check(len(objects) == 31 and set(replacements) <= {o.name for o in objects}, "object manifest mismatch")
    linked = [replacements.get(o.name,o) for o in objects]
    subprocess.run(["c++",*linked,"-lz","-llzma","-o",BINARY],check=True)
    test = ROOT/"pte_limit_test"
    subprocess.run([*flags,ROOT/"pte_limit_test.cc",replacements["mmu.o"],replacements["neighborhood.o"],
                    BUILD/"translation_prefetch.o","-o",test],check=True)
    fixture = subprocess.check_output([test],text=True).strip().splitlines()
    root = ROOT/"short"
    root.mkdir(exist_ok=True)
    env = {**os.environ, **ALLOC_ENV}
    gates = {}
    for case in CASES:
        summaries = {}
        for tag, binary, slots in (("frozen4",BUILD/"pim_ooo",4),("new4",BINARY,4),
                                  ("frozen1088",BUILD/"pim_ooo",1088),("new0",BINARY,0)):
            pipe, cfg = config_paths(case,slots)
            out = root/f"{case}-{tag}.json"
            with out.with_suffix(".log").open("w") as log:
                subprocess.run([binary,pipe,cfg,GATE,out],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
            summaries[tag] = read(out)["summary"]
        check(summaries["frozen4"] == summaries["new4"], "finite mode regression "+case)
        expected = summaries["new0"]
        verify_summary(expected,case)
        measured = expected["measurement"]
        check(measured["retired"] == 15872 and measured["warmup_instructions"] == 512, "short ROI")
        del expected["mmu_config"]["pte_line_limit"]
        # At 1088 slots this trace never exhausted the reference bound.
        check(summaries["frozen1088"]["mmu"]["peak_memory"] < 1088 and
              expected == summaries["frozen1088"], "unbounded high-cap control "+case)
        gates[case] = dict(cycles=measured["cycles"],peak_lines=expected["mmu"]["peak_memory"],
                           cache_refusals=measured["mmu"]["memory_port_rejections"], trace_records=measured["retired"])
    save(ROOT/"build.json",dict(status="passed",time=timestamp(),binary_sha256=sha(BINARY),
         frozen_binary_sha256=OLD_BINARY_SHA,objects={p.name:sha(p) for p in linked},
         changed_sources={n:sha(src/n) for n in ORIGINAL},fixture=fixture,short_cases=gates,
         short_input_sha256=sha(GATE)))

if __name__ == "__main__":
    run()
