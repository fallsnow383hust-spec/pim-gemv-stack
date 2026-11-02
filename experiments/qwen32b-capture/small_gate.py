"""One new 1.7B compatibility gate, independent from historical formal matrices."""
import array
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
from build_isolated import guards,run

ROOT=Path(__file__).resolve().parent


def comparison(a,b):
    x=array.array('f');x.frombytes(a.read_bytes());y=array.array('f');y.frombytes(b.read_bytes())
    assert len(x)==len(y) and all(math.isfinite(v) for v in x) and all(math.isfinite(v) for v in y)
    outside=sum(abs(v-w)>.02+.002*abs(w) for v,w in zip(x,y))
    width=49152;assert len(x) in (width,3*width)
    tops=[max(range(width),key=lambda i:x[row*width+i])==max(range(width),key=lambda i:y[row*width+i]) for row in range(len(x)//width)]
    return dict(logits=len(x),outside_tolerance=outside,max_abs=max(abs(v-w) for v,w in zip(x,y)),all_argmax_equal=all(tops),atol=.02,rtol=.002,byte_equal=a.read_bytes()==b.read_bytes(),passed=outside==0 and all(tops))


def main():
    r=ROOT/'small-compat-v1';assert r.is_dir()
    with (r/'gate.once').open('x') as f:f.write(str(os.getpid()))
    os.sched_setaffinity(0,{2})
    cg=Path('/sys/fs/cgroup')/next(l[3:].lstrip('/') for l in Path('/proc/self/cgroup').read_text().splitlines() if l.startswith('0::'))
    guards(cg)
    contract=json.loads((r/'contract.json').read_text());assert len(contract['prompt_token_ids'])==55
    (r/'prompt.ids').write_text(' '.join(map(str,contract['prompt_token_ids']))+'\n')
    teachers=contract.get('teacher_token_ids',contract.get('decode_input_token_ids'))
    assert teachers and len(teachers)>=2
    (r/'teacher.ids').write_text(' '.join(map(str,teachers[:2]))+'\n')
    model=Path('/home/xfy/projects/models/xeon-perf-additional-20261020/SmolLM2-1.7B-Instruct-bf16.gguf')
    assert model.stat().st_size==3424736480 # approved existing metadata, no payload hash/scan
    base=['--model',model,'--prompt-token-ids',r/'prompt.ids','--teacher-forcing-file',r/'teacher.ids','--expected-prompt-tokens','55','--warmup','1','--measured','1','--kv-cache-f32']
    gold=ROOT.parent/'stage513-build-v1/stage513-reference'
    assert hashlib.sha256(gold.read_bytes()).hexdigest()=='0760b74cc4cbf45de967e2e71c26451da12d5a0d6f1e3e3f1ca0e25977337097'
    for name,binary in [('old-reference',gold),('new-reference',ROOT/'reference-build/stage510-decode')]:
        d=r/name;d.mkdir()
        run('small-'+name,[binary,*base,'--output',d/'workload.json','--routing-output',d/'routing.json','--logits-output',d/'logits.f32'],cg)
    equal=comparison(r/'new-reference/logits.f32',r/'old-reference/logits.f32')
    (r/'loader-comparison.json').write_text(json.dumps(equal,indent=2)+'\n');assert equal['passed'],'loader/reference numeric gate'
    d=r/'capture';d.mkdir()
    pin='/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin'
    tool=ROOT/'source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so'
    argv=[pin,'-t',tool,'-native_boundaries','1','-sample_layers','24','-inventory_output',d/'inventory.json','-validation_full_output',r/'full.fifo','-t','1000000000','-o',r/'selected.fifo','-marker_output',d/'markers.jsonl','--',ROOT/'capture-build/stage513-decode',*base,'--traced','--output',d/'workload.json','--routing-output',d/'routing.json','--final-logits-output',d/'final-logits.f32']
    run('small-native-capture',argv,cg)
    raw=(r/'new-reference/logits.f32').read_bytes();(r/'new-reference/final-logits.f32').write_bytes(raw[-49152*4:])
    numeric=comparison(d/'final-logits.f32',r/'new-reference/final-logits.f32')
    (r/'numeric-comparison.json').write_text(json.dumps(numeric,indent=2)+'\n')
    (r/'result.json').write_text(json.dumps(dict(status='execution_complete',loader=equal,final_row_numeric=numeric,stream_equivalence='pending local independent validation',resource=guards(cg)),indent=2)+'\n')


if __name__=='__main__':
    try:main()
    except BaseException as e:
        (ROOT/'small-compat-v1/failure.json').write_text(json.dumps(dict(error=repr(e),at=time.time()),indent=2)+'\n');raise
