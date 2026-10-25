"""Local Windows verification build using a project-local Zig toolchain.

Requires a small read-only copy of the Stage532 patched ChampSim source and
fmt/nlohmann/zlib/lzma headers. Never connects to a server or launches a case.
"""
import argparse, concurrent.futures, hashlib, json, os, shutil, subprocess, sys
from pathlib import Path

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--build-root',type=Path,required=True)
    p.add_argument('--zig',type=Path,required=True)
    p.add_argument('--dll-dir',type=Path,required=True)
    p.add_argument('--tag',required=True)
    p.add_argument('--attempt',required=True)
    p.add_argument('--aux-only',action='store_true',help='Build the two standalone CTest helpers only')
    a=p.parse_args()
    a.source=a.source.resolve(); a.build_root=a.build_root.resolve(); a.zig=a.zig.resolve(); a.dll_dir=a.dll_dir.resolve()
    out=a.build_root/a.tag; out.mkdir(exist_ok=True)
    logs=out/a.attempt; logs.mkdir(exist_ok=False)
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(a.build_root/'zig-cache'))
    cs=out/'champsim'
    if not cs.exists(): shutil.copytree(a.build_root/'champsim',cs)
    # Windows LLP64: iterator differences are 64-bit but upstream bandwidth is
    # long (32-bit here). Explicit common type; applied identically to both builds.
    span=cs/'inc/util/span.h'
    span.write_text(span.read_text().replace('std::min(std::distance(begin, end), sz.amount_remaining())',
        'std::min<decltype(std::distance(begin, end))>(std::distance(begin, end), sz.amount_remaining())'))
    patch=a.source/'scripts/apply_bounded_core.py'
    if patch.exists(): subprocess.run([sys.executable,str(patch),str(cs)],check=True)
    (out/'module_decl.inc').write_text('// no legacy modules\n')
    compat=out/'windows_compat.h'
    compat.write_text('#pragma once\n#include <cstdlib>\n'
        'inline int setenv(const char* key,const char* value,int overwrite) { '
        'return !overwrite && std::getenv(key) ? 0 : _putenv_s(key,value); }\n'
        'inline int unsetenv(const char* key) { return _putenv_s(key, ""); }\n')
    inc=a.build_root/'deps/include'
    imports={'zlib': ['gzopen','gzclose','gzbuffer','gzdirect','gzgets','gzerror','gzeof','gzwrite'],
             'liblzma': ['lzma_stream_decoder','lzma_end','lzma_code','lzma_stream_buffer_bound','lzma_easy_buffer_encode']}
    libs=[]
    for dll,names in imports.items():
        definition=out/(dll+'.def'); lib=out/(dll+'.lib')
        definition.write_text('LIBRARY '+dll+'.dll\nEXPORTS\n'+'\n'.join(names)+'\n')
        subprocess.run([str(a.zig),'dlltool','-d',str(definition),'-l',str(lib),'-m','i386:x86-64'],check=True,env=env)
        shutil.copy2(a.dll_dir/(dll+'.dll'),out/(dll+'.dll'));libs.append(str(lib))
    local=a.source/'native/champsim_stage3'
    names='ooo_cpu register_allocator operable chrono bandwidth address extent channel cache cache_stats core_stats modules dram_controller dram_stats vmem'.split()
    sources=[cs/'src'/(n+'.cc') for n in names]+[cs/'prefetcher/no/no.cc',cs/'replacement/lru/lru.cc']
    own='physical_layout layout_tests runner tests oracle_tests amx_tests wide_trace_tests pim_pipeline shared_hierarchy'.split()
    if patch.exists(): own+=['bounded_pim','bounded_tests']
    sources += [local/(n+'.cc') for n in own]+[a.source/'native/mmu/mmu.cc',a.source/'native/mmu/translation_prefetch.cc']
    common=['-std=c++17','-O1','-g','-Wno-c++11-narrowing','-Dfsync=_commit','-include',str(compat),'-DCHAMPSIM_PIM_STAGE3','-DFMT_HEADER_ONLY','-D_CRT_SECURE_NO_WARNINGS',
        '-DPIM_VMEM_CC_SHA256="'+sha(cs/'src/vmem.cc')+'"','-DPIM_VMEM_H_SHA256="'+sha(cs/'inc/vmem.h')+'"']
    for folder in [local,a.source/'native/mmu',cs/'inc',cs/'prefetcher/no',cs/'replacement/lru',inc,out]: common+=['-I',str(folder)]
    if a.aux_only:
        for name in ['host_async_tests','exact_latency_tests']:
            with (logs/(name+'.log')).open('x') as f:
                subprocess.run([str(a.zig),'c++',*common,'-Wall','-Wextra','-Werror',str(local/(name+'.cc')),'-o',str(out/(name+'.exe'))],
                    check=True,env=env,stdout=f,stderr=subprocess.STDOUT)
        print('PASS auxiliary builds',flush=True)
        return
    def compile_one(pair):
        idx,src=pair; obj=out/(str(idx)+'-'+src.stem+'.o')
        cmd=[str(a.zig),'c++',*common,'-Wall','-Wextra',*(['-Werror'] if src in [local/(n+'.cc') for n in own] else []),'-c',str(src),'-o',str(obj)]
        with (logs/(str(idx)+'-'+src.stem+'.log')).open('w') as f:
            result=subprocess.run(cmd,env=env,stdout=f,stderr=subprocess.STDOUT)
        if result.returncode: raise RuntimeError('compile failed: '+str(src)+'; see '+str(logs))
        print('BUILT',src.name,flush=True)
        return str(obj)
    (logs/'inputs.json').write_text(json.dumps({'sources':{str(s):sha(s) for s in sources},'compiler':sha(a.zig),'common':common,
        'dependencies':{str(p):sha(p) for p in inc.rglob('*') if p.is_file()},'dlls':{k:sha(a.dll_dir/(k+'.dll')) for k in imports}},indent=2))
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: objects=list(pool.map(compile_one,enumerate(sources)))
    exe=out/'pim_ooo.exe'
    with (logs/'link.log').open('w') as f:
        subprocess.run([str(a.zig),'c++',*objects,*libs,'-o',str(exe)],env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
    (logs/'build.json').write_text(json.dumps({'status':'passed','binary':str(exe),'sha256':sha(exe),'source':str(a.source)},indent=2))
    print('PASS',exe,flush=True)

if __name__=='__main__': main()
