"""Diagnose strict numeric failure using the untouched original native path.
No new timing capture, no repeat of completed references, no threshold change.
"""
import hashlib
import json
import os
from pathlib import Path
import time
from build_isolated import guards,run
from small_gate import comparison

ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent


def main():
    d=ROOT/'numeric-origin-v1';d.mkdir(exist_ok=False)
    os.sched_setaffinity(0,{2});os.environ['PIM_STAGE512_NATIVE_GEMV']='1'
    for key in ['PIM_STAGE512_VERIFY_GEMV','PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT']:os.environ.pop(key,None)
    cg=Path('/sys/fs/cgroup')/next(l[3:].lstrip('/') for l in Path('/proc/self/cgroup').read_text().splitlines() if l.startswith('0::'));guards(cg)
    binary=BASE/'stage513-followup-v2/stage513-numeric'
    tool=BASE/'stage513-source-v1/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so'
    assert hashlib.sha256(binary.read_bytes()).hexdigest()=='1fbb74628a87f0266377e9290e021bc2040b151d9397d70472940e32bea0bc3d'
    assert hashlib.sha256(tool.read_bytes()).hexdigest()=='742e9a1daa986d58799476a2854603286e8a38795ff02915cc3ec95814bb1616'
    src=(BASE/'stage513-followup-v2/integrations/llama_cpp/stage510_decode.cpp').read_text();assert '--prompt-token-ids' in src and 'PIM_STAGE513_NUMERIC_DIAGNOSTIC' in src
    old=ROOT/'small-compat-v1';new=ROOT/'small-compat-v2'
    argv=['/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin','-t',tool,'-native_boundaries','1','-functional_only','1','-o',d/'functional-only.jsonl','-marker_output',d/'functional-only.markers.jsonl','--',binary,'--model','/home/xfy/projects/models/xeon-perf-additional-20261020/SmolLM2-1.7B-Instruct-bf16.gguf','--prompt-token-ids',old/'prompt.ids','--teacher-forcing-file',old/'teacher.ids','--warmup','1','--measured','1','--expected-prompt-tokens','55','--kv-cache-f32','--output',d/'workload.json','--routing-output',d/'routing.json','--logits-output',d/'logits.f32']
    run('numeric-origin',argv,cg)
    raw=(d/'logits.f32').read_bytes();assert len(raw)==3*49152*4
    (d/'final-logits.f32').write_bytes(raw[-49152*4:])
    for n in ['functional-only.jsonl','functional-only.markers.jsonl']:
        p=d/n;assert not p.exists() or p.stat().st_size==0,'diagnostic emitted timing trace'
    a=json.loads((d/'workload.json').read_text());b=json.loads((new/'capture/workload.json').read_text())
    for k in ['prompt_token_ids','decode_input_token_ids','context_capacity','vocab_size','kv_cache_type','completed_decode_tokens']:assert a[k]==b[k],k
    old_new=comparison(new/'capture/final-logits.f32',d/'final-logits.f32')
    old_cpu=comparison(d/'logits.f32',old/'old-reference/logits.f32')
    (d/'result.json').write_text(json.dumps(dict(status='diagnosis_complete',old_native_vs_new_capture_final=old_new,old_native_vs_cpu_three_rows=old_cpu,strict_numeric_failure_preserved=True,performance_claim=False,resource=guards(cg)),indent=2)+'\n')


if __name__=='__main__':
    try:main()
    except BaseException as e:
        (ROOT/'numeric-origin-failure.json').write_text(json.dumps(dict(error=repr(e),at=time.time()),indent=2)+'\n');raise
