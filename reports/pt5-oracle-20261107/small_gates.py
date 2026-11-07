"""Exact old/new four-level trace equivalence, then seven five-level fixture gates."""
import hashlib
import json
import os
from pathlib import Path
import resource
import build_remote as build
from runtime import config
from validate import validate

ROOT=Path(__file__).resolve().parent


def read(p):return json.loads(p.read_bytes())


def main():
    os.sched_setaffinity(0,{8});os.nice(10)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
    build.ATTEMPT='small-gates-new-layout'
    d=ROOT/'small-gates-new-layout';d.mkdir(exist_ok=False)
    frozen=read(ROOT/'frozen-build.json')
    old=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage537-scale-pilot-v1/release/pim_ooo')
    assert hashlib.sha256(old.read_bytes()).hexdigest()==frozen['original_binary_sha256']
    settings=read(ROOT/'smollm17-settings.json')
    cfg=config(settings,'baseline')
    (d/'baseline.json').write_text(json.dumps(cfg))
    result={}
    for label,binary,mmu in [('old4',old,'mmu4.cfg'),('new4',ROOT/'build-4-link-fix/pim_ooo','mmu4.cfg')]:
        fd=os.memfd_create(label)
        with os.fdopen(os.dup(fd),'wb') as f:f.write(binary.read_bytes())
        os.fchmod(fd,0o700)
        try:build.run(label,[f'/proc/{os.getpid()}/fd/{fd}',str(d/'baseline.json'),str(ROOT/mmu),str(ROOT/'synthetic.jsonl'),str(d/(label+'.json'))],d)
        finally:os.close(fd)
    old_result=read(d/'old4.json');new_result=read(d/'new4.json')
    assert old_result==new_result,'exact four-level output equivalence failed'
    result['four_level_full_output_equal']=True
    lines=[json.loads(s) for s in (ROOT/'synthetic.jsonl').read_text().splitlines()]
    header,vm=lines[:2];events=lines[2:]
    assert [e['event_seq'] for e in events]==list(range(len(events)))
    begin=header['measurement_begin_event_seq']
    job=dict(model='synthetic',unit='fixture',warmup_layers=None,warmup_begin=0,begin=begin,end=len(events),expected_pim=sum(e['event']=='PIM_OP' for e in events[begin:]))
    check=dict(settings,model='synthetic',page_count=sum(s['length']//s['page_size'] for s in vm['segments']))
    baseline=None
    for mode in ('baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc'):
        cfg=config(settings,mode);(d/(mode+'.config.json')).write_text(json.dumps(cfg))
        fd=os.memfd_create('five-level-fixture')
        with os.fdopen(os.dup(fd),'wb') as f:f.write((ROOT/'build-5-link-fix/pim_ooo').read_bytes())
        os.fchmod(fd,0o700)
        try:build.run(mode,[f'/proc/{os.getpid()}/fd/{fd}',str(d/(mode+'.config.json')),str(ROOT/'mmu5.cfg'),str(ROOT/'synthetic.jsonl'),str(d/(mode+'.json'))],d)
        finally:os.close(fd)
        metrics=validate(read(d/(mode+'.json')),check,job,mode,baseline)
        if mode=='baseline':baseline=metrics
        result[mode]=metrics
    build.write(ROOT/'small-gates-passed.json',result)
    receipt=read(ROOT/'build-complete.json')
    receipt['status']='built_layout_and_four_level_regression_passed_trace_equivalence_passed'
    build.write(ROOT/'build-complete.json',receipt)


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        build.write(ROOT/'small-gates-failure.json',dict(error=repr(exc)))
        raise
