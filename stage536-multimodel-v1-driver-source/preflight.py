"""Small functional reference gate under the existing PIM resource limits."""
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time
from audit import BASE, MODELS, GIB, header

sys.path.insert(0,str(BASE/'stage534-validation-r1/stage534-split-pim-v1-driver-source'))
import linux_gate

def save(p,v):
    Path(p).write_text(json.dumps(v,indent=2)+'\n')

def main():
    name='smollm2-17b'
    root=BASE/'stage536-reference-gate-v1'
    if root.exists():
        raise RuntimeError('refuse restart/overwrite')
    before=linux_gate.resources(BASE)
    if before['disk_free'] < 125*GIB or before['mem_available'] < 20*GIB or before['stage_storage'] >= 55*GIB:
        raise RuntimeError('existing-limit preflight admission')
    contracts=json.loads(Path(__file__).with_name('contracts.json').read_text())
    c=contracts[name]
    h=header(MODELS[name])
    assert h['layers']==c['layers'] and h['model_bytes']==c['bytes']
    assert h['expected_pim_tiles_per_decode']==c['tiles_per_decode']
    root.mkdir()
    for kind,ids in [('prompt',c['prompt_token_ids']),('teacher',c['teacher_token_ids'][:2])]:
        (root/(kind+'.ids')).write_text('\n'.join(map(str,ids))+'\n')
    exe=BASE/'stage513-build-v1/stage513-reference'
    cmd=['taskset','-c','18','/usr/bin/time','-v','-o',str(root/'resources.txt'),str(exe),
         '--model',MODELS[name],'--prompt-token-ids',str(root/'prompt.ids'),
         '--expected-prompt-tokens','55','--teacher-forcing-file',str(root/'teacher.ids'),
         '--warmup','1','--measured','1','--kv-cache-f32',
         '--output',str(root/'workload.json'),'--routing-output',str(root/'routing.json')]
    def limits():
        resource.setrlimit(resource.RLIMIT_AS,(12*GIB,)*2)
        resource.setrlimit(resource.RLIMIT_FSIZE,(64*1024**2,)*2)
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    p=None;peak=0;start=time.monotonic()
    try:
        with (root/'reference.log').open('x') as f:
            p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,
                env={**os.environ,'PIM_STAGE512_NATIVE_GEMV':'0'},start_new_session=True,preexec_fn=limits)
        while p.poll() is None:
            r=linux_gate.resources(BASE)
            rss,swap=linux_gate.process_rss(p.pid);peak=max(peak,rss)
            assert time.monotonic()-start<180 and rss<12*GIB and swap==0
            assert r['mem_available']>=16*GIB and r['disk_free']>=115*GIB and r['stage_storage']<55*GIB
            time.sleep(.3)
        assert p.returncode==0,'reference exited '+str(p.returncode)
        w=json.loads((root/'workload.json').read_text())
        route=json.loads((root/'routing.json').read_text())
        assert w['passed'] and w['completed_decode_tokens']==2 and w['context_capacity']==256
        assert w['prompt_token_ids']==c['prompt_token_ids'] and w['decode_input_token_ids']==c['teacher_token_ids'][:2]
        assert w['warmup_decode_tokens']==w['measured_decode_tokens']==1 and w['threads']==1 and w['kv_cache_type']=='f32'
        for phase in ('warmup_decode','measured_decode'):
            rows=[x for x in route['records'] if x['route']=='pim_bf16_gemv' and x['phase']==phase]
            assert sum(x['calls'] for x in rows)==c['gemv_calls_per_decode']
            assert sum(((x['reduction']+31)//32)*((x['outputs']+31)//32)*x['calls'] for x in rows)==c['tiles_per_decode']
        result=dict(status='passed',model=name,at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            seconds=time.monotonic()-start,peak_tree_rss_bytes=peak,
            reference_sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),
            scope='full-layer 1+1 reference API/finite-output/shape gate; no Pin trace, no Oracle result',
            resources_before=before)
        save(root/'validation.json',result)
        print(json.dumps(result),flush=True)
    except BaseException as e:
        if p is not None and p.poll() is None:
            assert os.getpgid(p.pid)==p.pid and os.getsid(p.pid)==p.pid
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
        save(root/'failure.json',dict(error=str(e),seconds=time.monotonic()-start,peak_tree_rss_bytes=peak))
        raise

if __name__=='__main__':main()
