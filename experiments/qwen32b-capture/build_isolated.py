"""Build only a new task-owned source tree, serially under the approved cgroup."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import time
from datetime import datetime
from gate_probe import proc, resources
from patch_sources import patch

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent
GIB=2**30


def write(name,data):
    (ROOT/name).write_text(json.dumps(data,indent=2)+'\n')


def guards(cg):
    r=resources(cg)
    assert r['mem']['MemAvailable']>=32*GIB
    assert r['swap_current']==0 and all(s.get('VmSwap',0)==0 for s in r['processes'])
    assert sum(s.get('VmRSS',0) for s in r['processes'])<8*GIB
    assert shutil.disk_usage(ROOT).free>=32*GIB
    auth=json.loads((ROOT/'AUTHORIZATION.json').read_text())
    assert time.time()<datetime.fromisoformat(auth['deadline_utc']).timestamp()
    return r


def run(name,argv,cg):
    start=time.time();record=dict(argv=[str(x) for x in argv],started=start)
    with (ROOT/(name+'.stdout.log')).open('xb') as out,(ROOT/(name+'.stderr.log')).open('xb') as err:
        p=subprocess.Popen(record['argv'],stdin=subprocess.DEVNULL,stdout=out,stderr=err,start_new_session=True)
        identity=proc(p.pid);record['identity']=identity;write(name+'-launch.json',record)
        try:
            with (ROOT/(name+'-resources.jsonl')).open('x') as audit:
                while p.poll() is None:
                    assert time.time()-start<1800,'build subjob 30 minute limit'
                    r=guards(cg);audit.write(json.dumps(r,separators=(',',':'))+'\n');audit.flush()
                    time.sleep(1)
            assert p.returncode==0, 'build return code '+str(p.returncode)
            record.update(status='passed',returncode=p.returncode,ended=time.time())
        except BaseException as e:
            record.update(status='failed',error=repr(e),scene=resources(cg))
            current=proc(p.pid)
            if current and identity and current['start_ticks']==identity['start_ticks'] and current['pgid']==p.pid:
                os.killpg(p.pid,signal.SIGTERM)
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=3)
            write(name+'-result.json',record);raise
    write(name+'-result.json',record)


def main():
    assert ROOT.name=='qwen32b-capture-20261102-v1'
    with (ROOT/'build.once').open('x') as f:f.write(str(os.getpid()))
    os.sched_setaffinity(0,{2})
    cg=Path('/sys/fs/cgroup')/next(l[3:].lstrip('/') for l in Path('/proc/self/cgroup').read_text().splitlines() if l.startswith('0::'))
    assert (cg/'memory.max').read_text().strip()==str(7*GIB)
    assert (cg/'memory.high').read_text().strip()==str(6*GIB)
    assert (cg/'memory.swap.max').read_text().strip()=='0'
    assert resource.getrlimit(resource.RLIMIT_AS)==(128*GIB,128*GIB)
    guards(cg)
    original=BASE/'stage513-build-v1/llama.cpp-stage512-clean'
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=original).decode().strip()
    assert revision=='930e2fa5995789efbf249a8bf61325bb626e417b'
    listing=subprocess.check_output(['git','ls-files','-z'],cwd=original).decode().split('\0')
    manifest=[]
    skip={'.gguf','.safetensors','.bin','.zip','.png','.jpg','.jpeg','.pdf','.mp4','.wav','.webp'}
    for n in listing:
        if not n:continue
        p=original/n
        if not p.is_file() or p.suffix.lower() in skip:continue
        assert p.stat().st_size<10*1024*1024
        dst=ROOT/'llama-source'/n;dst.parent.mkdir(exist_ok=True,parents=True)
        data=p.read_bytes();dst.write_bytes(data)
        manifest.append(dict(path='llama-source/'+n,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
    old=BASE/'stage513-source-v1'
    allowed={'.h','.hpp','.c','.cpp','.S','.cmake','.sh','.py','.inc'}
    for directory in ['integrations/llama_cpp','integrations/champsim','integrations/pim_native','stage5']:
        for p in (old/directory).rglob('*'):
            if not p.is_file() or not (p.suffix in allowed or p.name in ['CMakeLists.txt','Makefile']):continue
            if any(s in ['obj-intel64','__pycache__','build','.git'] for s in p.parts):continue
            assert p.stat().st_size<1024*1024
            n=p.relative_to(old);dst=ROOT/'source'/n;dst.parent.mkdir(exist_ok=True,parents=True)
            data=p.read_bytes();dst.write_bytes(data)
            manifest.append(dict(path='source/'+str(n),bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
    assert sum(x['bytes'] for x in manifest)<256*1024*1024
    write('source-before-patch.json',dict(revision=revision,files=manifest))
    patch(ROOT)
    for n in ['sample_output.h','sample_inventory.inc']:
        shutil.copyfile(ROOT/n,ROOT/'source/integrations/champsim'/n)
    changed=[ROOT/'llama-source/src/llama-model.cpp',ROOT/'source/integrations/llama_cpp/stage510_decode.cpp']
    changed += [ROOT/'source/integrations/champsim'/n for n in ['pim_mix_tracer_v10.cpp','native_pim_pin.inc','sample_output.h','sample_inventory.inc']]
    write('source-after-patch.json',{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in changed})
    source=ROOT/'source/integrations/llama_cpp'
    run('capture-configure',['cmake','-S',source/'stage513','-B',ROOT/'capture-build','-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DSTAGE512_LLAMA_SOURCE='+str(ROOT/'llama-source')],cg)
    run('capture-build',['cmake','--build',ROOT/'capture-build','--target','stage510-decode','--parallel','1'],cg)
    run('reference-configure',['cmake','-S',source,'-B',ROOT/'reference-build','-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DSTAGE510_LLAMA_SOURCE='+str(ROOT/'llama-source')],cg)
    run('reference-build',['cmake','--build',ROOT/'reference-build','--target','stage510-decode','--parallel','1'],cg)
    sdk='/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux'
    run('tracer-build',['make','-C',ROOT/'source/integrations/champsim','-j1','PIN_ROOT='+sdk,'obj-intel64/pim_mix_tracer_v12.so'],cg)
    files=[ROOT/'capture-build/stage512/stage510/stage513-decode',ROOT/'reference-build/stage510-decode',ROOT/'source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so']
    # Output location is verified from the new build only, never guessed for execution.
    if not files[0].exists():
        candidates=list((ROOT/'capture-build').rglob('stage513-decode'));assert len(candidates)==1;files[0]=candidates[0]
    write('build-result.json',dict(status='passed',binaries={str(p.relative_to(ROOT)):dict(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files},resource=guards(cg)))


if __name__=='__main__':
    try:main()
    except BaseException as e:
        write('build-failure.json',dict(error=repr(e),at=time.time()));raise
