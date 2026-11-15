"""Build the shared-ITLB ChampSim runner against the November 11 frozen sources."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / 'reports/neighborhood-speedup-20261111/source/native'
LOCAL = ('bounded_pim bounded_tests physical_layout layout_tests runner tests oracle_tests '
         'amx_tests wide_trace_tests pim_pipeline shared_hierarchy').split()
CORE = ('ooo_cpu register_allocator operable chrono bandwidth address extent channel cache '
        'cache_stats core_stats modules dram_controller dram_stats vmem').split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--champsim', type=Path, required=True, help='Patched Stage 534 ChampSim tree')
    parser.add_argument('--include', type=Path, required=True, help='fmt and nlohmann include directory')
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--page-table-levels', type=int, choices=(4, 5), default=4)
    parser.add_argument('--compiler', default='c++')
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--cygwin', action='store_true', help='Drive paths for local Cygwin validation')
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    root, build = args.champsim.resolve(), args.build.resolve()
    build.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    if args.cygwin:
        env['PATH'] = str(Path(args.compiler).resolve().parent) + os.pathsep + env['PATH']

    def argpath(p):
        p = Path(p).resolve()
        if args.cygwin:
            return '/cygdrive/' + p.drive[0].lower() + p.as_posix()[2:]
        return str(p)

    # Stage an overlay so quoted includes within frozen sources resolve to the
    # same new headers as the modified sources, including the retained tests.
    for part in ('mmu', 'champsim_stage3'):
        target = build / 'source' / part
        target.mkdir(parents=True, exist_ok=True)
        for src in (BASE / part).iterdir():
            if src.is_file() and src.suffix in {'.cc', '.h', '.inc'}:
                newer = HERE / 'source/native' / part / src.name
                shutil.copyfile(newer if newer.exists() else src, target / src.name)
    (build / 'module_decl.inc').write_text('// No legacy modules.\n')
    mmu, runner = build / 'source/mmu', build / 'source/champsim_stage3'
    vm = {'CC':root / 'src/vmem.cc', 'H':root / 'inc/vmem.h'}
    vm_hash = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in vm.items()}
    expected = {'CC':'318f763b38b8e0cd66282528ad595e99442a1caf8514839f929d62cbd8277343',
                'H':'c1495a28eb6bcbfec259c0ff1326f8fdb66ad4d58cae6037f2fec997505e73ff'}
    if vm_hash != expected:
        raise ValueError('Pinned ChampSim VirtualMemory source mismatch')
    includes = [root/'inc', mmu, root/'prefetcher/no', root/'replacement/lru',
                args.include, runner, build]
    flags = ['-std=c++17','-O1','-DNDEBUG','-DCHAMPSIM_PIM_STAGE3',
             f'-DPIM_PAGE_TABLE_LEVELS={args.page_table_levels}','-DFMT_HEADER_ONLY']
    flags += [f'-DPIM_VMEM_{k}_SHA256="{v}"' for k, v in vm_hash.items()]
    flags += ['-I' + argpath(p) for p in includes]
    sources = [runner/(name+'.cc') for name in LOCAL]
    sources += [mmu/(name+'.cc') for name in ('mmu','translation_prefetch','neighborhood')]
    sources += [root/'src'/(name+'.cc') for name in CORE]
    sources += [root/'prefetcher/no/no.cc',root/'replacement/lru/lru.cc']
    def compile_one(src):
        obj = build / (src.stem+'.o')
        cmd = [args.compiler,*flags,'-c',argpath(src),'-o',argpath(obj)]
        with (build / (src.stem+'.log')).open('w') as log:
            subprocess.run(cmd,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        return obj
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as jobs:
        objects = list(jobs.map(compile_one,sources))
    binary = build / ('pim_ooo.exe' if args.cygwin else 'pim_ooo')
    subprocess.run([args.compiler,*map(argpath,objects),'-lz','-llzma','-o',argpath(binary)],
                   env=env,check=True)
    print(json.dumps({'binary':str(binary),'sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),
                      'page_table_levels':args.page_table_levels,'vmem':vm_hash}))


if __name__ == '__main__':
    main()
