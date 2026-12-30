"""Recompile the modified objects and the engine allocator and relink the pinned native FS ELF."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import time

OUT = Path(__file__).resolve().parent.parent
ROOT = OUT.parent
LAYER = ROOT / "fs-qwen32-layer-20261127-v1"
NATIVE = ROOT / "fs-leaf-handoff-20261125-v1/gem5"
ORACLE = ROOT / "qwen32-layer-oracles-20261125-v1"
PREFIX = "build/PIM_MICRO/"
RESERVE = 32 * 2**30
PARENT_ELF = "9860edba2e641b8b4230e6d7b424ad740766e5692b8f8cdc0e75f6b37e70a0a5"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def headroom():
    available = next(
        line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemAvailable:")
    )
    return (int(available) * 1024 > RESERVE
            and shutil.disk_usage(OUT).free > RESERVE)


def save(path, record):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(record, indent=2) + "\n")
    temp.replace(path)


def invoke(argv, log):
    if not headroom():
        raise RuntimeError("host memory or disk reserve")
    with log.open("w") as stream:
        child = subprocess.Popen(argv, cwd=NATIVE, stdout=stream,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        try:
            start = time.monotonic()
            while child.poll() is None:
                if time.monotonic()-start > 7050 or not headroom():
                    raise RuntimeError("host reserve while running " + log.name)
                time.sleep(1)
            if child.returncode:
                raise RuntimeError(f"{log.name}: exit {child.returncode}")
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                child.wait(timeout=15)


def build(variant):
    assert sha(LAYER / "gem5.opt") == PARENT_ELF
    plans = (LAYER / "scons-layer-plan.log").read_text().splitlines()
    directory = OUT / ("build-" + variant)
    directory.mkdir(exist_ok=False)
    source = OUT / "src"
    objects = {
        "arch/x86/tlb.o": "arch/x86/tlb.cc",
        "arch/x86/pagetable_walker.o": "arch/x86/pagetable_walker.cc",
        "src/pim/pim_o3.o": "pim/pim_o3.cc",
        "src/pim/pim_inst.o": "pim/pim_inst.cc",
        "cpu/o3/iew.o": "cpu/o3/iew.cc",
        "python/_m5/param_PimEngine.o": NATIVE / PREFIX / "python/_m5/param_PimEngine.cc",
        "src/pim/pim_engine.o": "pim/pim_engine.cc",
    }
    if variant == "bp":
        objects["mem/cache/base.o"]="mem/cache/base.cc"
        objects["mem/dram_interface.o"]="mem/dram_interface.cc"
        objects["mem/cache/cache.o"] = "mem/cache/cache.cc"

    def planned(target):
        line, = [line for line in plans if line.startswith(
            "g++ -o " + PREFIX + target + " ")]
        return shlex.split(line)

    def compile_object(item):
        target, src = item
        if target not in ("src/pim/pim_engine.o","arch/x86/pagetable_walker.o"):
            # Reuse untouched objects from the W16 build.
            unchanged=ROOT/'fs-sw-20261230-v1'
            assert json.loads((unchanged/'build-bp/build-result.json').read_bytes())['binary_sha256']=='f965a4ea2954d477db4b239f978a86bbee2a62170401eaf716b43dd5fe8c8f00'
            assert sha(unchanged/'src/ptime.hh')==sha(OUT/'src/ptime.hh')
            if isinstance(src,str) and (OUT/'src'/src).exists():assert sha(unchanged/'src'/src)==sha(OUT/'src'/src)
            shutil.copyfile(unchanged / "build-bp"  / Path(target).name, directory / Path(target).name)
            return
        argv = planned("arch/x86/pagetable_walker.o")
        argv[argv.index("-o") + 1] = str(directory / Path(target).name)
        index, = [i for i, value in enumerate(argv)
                  if value.endswith("arch/x86/pagetable_walker.cc")]
        argv[index] = str(source / src)
        argv[1:1] = ["-I" + str(source), "-I" + str(LAYER / "src")]
        invoke(argv, directory / (Path(target).name + ".log"))

    record = {"variant": variant, "parent_elf_sha256": PARENT_ELF,
              "started": time.time(), "status": "failed"}
    try:
        record["source_sha256"] = {
            str(path.relative_to(source)): sha(path)
            for path in sorted(source.rglob("*")) if path.is_file()
        }
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            list(pool.map(compile_object, objects.items()))
        replace = {
            PREFIX + target: directory / Path(target).name for target in objects
        } | {
            PREFIX + "src/pim/pim_mmu.o": ORACLE / "pim_mmu.o",
            PREFIX + "src/pim/pim_mmu_stride.o": ORACLE / "pim_mmu_stride.o",
            PREFIX + "python/_m5/param_PimMmu.o": ORACLE / "param_PimMmu.o",
            PREFIX + "gem5.opt": directory / "gem5.opt",
        }
        link = planned("gem5.opt")
        assert set(replace) <= set(link), set(replace) - set(link)
        invoke([str(replace.get(arg, arg)) for arg in link],
               directory / "link.log")
        record.update(status="complete", binary_sha256=sha(directory / "gem5.opt"))
    except BaseException as exc:
        record["error"] = repr(exc)
        raise
    finally:
        record["ended"] = time.time()
        save(directory / "build-result.json", record)


PREV = ROOT / "fs-w16-20261229-v1"
HERE = OUT/"experiments"
if __name__=="__main__":
    assert __debug__ and headroom() and os.sched_getaffinity(0)=={24}
    assert sha(PREV/"build-bp/gem5.opt")=="64ddc5214b6aeaab7691340774015ede83339aab4065e24be5fe7109e18d214f"
    manifest=json.loads((HERE/"sources.json").read_bytes())
    if not (OUT/"src").exists():
        shutil.copytree(PREV/"src",OUT/"src")
        for n,(before,after) in manifest.items():
            if not (OUT/n).exists():
                (OUT/n).parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(NATIVE/n,OUT/n)
            assert sha(OUT/n)==before
        subprocess.run(["patch","-p1","--batch","--fuzz=0","-i",HERE/"measurement.patch"],cwd=OUT,check=True)
    for n,(_,after) in manifest.items():
        assert sha(OUT/n)==after
    shutil.copyfile(HERE/"ptime.hh",OUT/"src/ptime.hh")
    build("bp")
