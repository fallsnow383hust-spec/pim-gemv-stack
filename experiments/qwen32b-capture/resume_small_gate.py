"""Correct the diagnosed missing native-enable environment; never rerun references."""
import hashlib
import json
import os
from pathlib import Path
import time
from build_isolated import guards,run
from small_gate import comparison

ROOT=Path(__file__).resolve().parent


def main():
    previous=ROOT/'small-compat-v1';r=ROOT/'small-compat-v2'
    assert 'native Pin handshake required' in (ROOT/'small-native-capture.stderr.log').read_text()
    assert (previous/'capture/markers.jsonl').stat().st_size==0, 'previous ROI unexpectedly began; stop for audit'
    assert json.loads((previous/'loader-comparison.json').read_text())['byte_equal']
    with (r/'gate.once').open('x') as f:f.write(str(os.getpid()))
    deadline=json.loads((ROOT/'small-gate-deadline.json').read_text())['deadline_epoch'];assert time.time()<deadline
    os.sched_setaffinity(0,{2})
    cg=Path('/sys/fs/cgroup')/next(l[3:].lstrip('/') for l in Path('/proc/self/cgroup').read_text().splitlines() if l.startswith('0::'))
    guards(cg)
    os.environ['PIM_STAGE512_NATIVE_GEMV']='1'
    for n in ['PIM_STAGE512_VERIFY_GEMV','PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT']:os.environ.pop(n,None)
    (r/'environment.json').write_text(json.dumps(dict(PIM_STAGE512_NATIVE_GEMV='1',reason='restore required original capture invocation setting; v1 never entered ROI',original_deadline_epoch=deadline),indent=2)+'\n')
    model='/home/xfy/projects/models/xeon-perf-additional-20261020/SmolLM2-1.7B-Instruct-bf16.gguf'
    pin='/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin'
    d=r/'capture';d.mkdir()
    argv=[pin,'-t',ROOT/'source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so','-native_boundaries','1','-sample_layers','24','-inventory_output',d/'inventory.json','-validation_full_output',r/'full.fifo','-t','1000000000','-o',r/'selected.fifo','-marker_output',d/'markers.jsonl','--',ROOT/'capture-build/stage513-decode','--model',model,'--prompt-token-ids',previous/'prompt.ids','--teacher-forcing-file',previous/'teacher.ids','--expected-prompt-tokens','55','--warmup','1','--measured','1','--kv-cache-f32','--traced','--output',d/'workload.json','--routing-output',d/'routing.json','--final-logits-output',d/'final-logits.f32']
    run('small-native-capture-v2',argv,cg)
    assert time.time()<deadline
    raw=(previous/'new-reference/logits.f32').read_bytes();(r/'reference-final-logits.f32').write_bytes(raw[-49152*4:])
    numeric=comparison(d/'final-logits.f32',r/'reference-final-logits.f32')
    (r/'result.json').write_text(json.dumps(dict(status='execution_complete',final_row_numeric=numeric,stream_equivalence='pending local independent validation',resource=guards(cg)),indent=2)+'\n')


if __name__=='__main__':
    try:main()
    except BaseException as e:
        (ROOT/'small-compat-v2/failure.json').write_text(json.dumps(dict(error=repr(e),at=time.time()),indent=2)+'\n');raise
