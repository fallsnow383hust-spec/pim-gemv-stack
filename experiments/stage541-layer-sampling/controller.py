"""Automatic fixed-definition references and layer-sampling calibration."""
import json
import os
from pathlib import Path
import resource
import sys
import time
from remote_common import ROOT,write_json,stamp,guard,snapshot,bounded_command,sha
from run_remote import run

CASES=('baseline','pim_l1','pim_stlb','pc_role_stride')
STATE=dict(schema='stage541-controller-v1',status='starting',started=None,completed=[],
           planned_formal_cases=120,planned_gates=2,current=None)
STARTED=time.monotonic()

def remaining(maximum):
    value=min(maximum,72*3600-(time.monotonic()-STARTED))
    if value<=0:raise TimeoutError('campaign 72 hour cap')
    return value

def save():write_json(ROOT/'state.json',STATE)
def event(kind,**kwargs):
    with (ROOT/'events.jsonl').open('a') as f:f.write(json.dumps(dict(time=stamp(),event=kind,**kwargs),separators=(',',':'))+'\n')

def execute(settings,job,case,label,cache=None,expected=None,seconds=12*3600):
    STATE.update(status='running',current=label);save();event('CASE_STARTED',label=label)
    result=run(settings,job,case,label,cache,expected,remaining(seconds))
    STATE['completed'].append(dict(label=label,model=settings['model'],unit=job['unit'],case=case,
                                  warmup_layers=job.get('warmup_layers'),seconds=result['seconds'],
                                  gate=bool(expected),result_sha256=sha(ROOT/'runs'/label/'result.json')))
    save();event('CASE_VALIDATED',label=label,cycles=result['metrics']['cycles'])

def make_job(settings,unit,warm):
    return dict(model=settings['model'],unit=unit['name'],begin=unit['begin'],end=unit['end'],
                warmup_begin=unit['warmup_begins'][str(warm)],warmup_layers=warm,
                expected_pim=unit['expected_pim'])

def prepare_cache(settings,unit):
    label=settings['model']+'-'+unit['name']
    directory=ROOT/'cache'/label;directory.mkdir(parents=True,exist_ok=False)
    job=make_job(settings,unit,1);job['producer_result']=str(directory/'producer.json')
    write_json(directory/'job.json',job)
    cache=directory/'trace.jsonl.gz'
    STATE.update(status='preparing_sample',current=label);save();event('CACHE_STARTED',label=label)
    bounded_command('prepare-'+label,['python3','-B',str(ROOT/'stream_native.py'),str(ROOT/(settings['model']+'-settings.json')),
                    str(directory/'job.json'),'--output',str(cache)],remaining(6*3600))
    producer=json.loads((directory/'producer.json').read_text());assert producer['status']=='passed'
    request=dict(label=label,relative_path=str(cache.relative_to(ROOT)),bytes=cache.stat().st_size,
                 sha256=producer['compressed_sha256'],metadata_path=str((directory/'producer.json').relative_to(ROOT)))
    write_json(ROOT/'archive-request.json',request)
    event('CACHE_READY',**request)
    return cache,request

def wait_archived(cache,request):
    STATE.update(status='waiting_for_local_archive',current=request['label']);save()
    started=time.monotonic()
    while True:
        remaining(12*3600)
        guard(snapshot())
        p=ROOT/'archive-ack.json'
        if p.exists():
            ack=json.loads(p.read_text())
            if ack.get('label')==request['label'] and ack.get('sha256')==request['sha256'] and ack.get('bytes')==request['bytes']:
                assert cache.resolve().is_relative_to((ROOT/'cache').resolve()) and cache.name=='trace.jsonl.gz'
                # This newly generated RAM copy is removed only after a verified local archive.
                cache.unlink();event('CACHE_ARCHIVED_LOCALLY',**ack)
                return
        if time.monotonic()-started>12*3600:raise TimeoutError('local archive acknowledgement absent for 12 hours')
        time.sleep(15)

def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_AS,(12*1024**3,12*1024**3))
    os.sched_setaffinity(0,{2,6})
    started=time.monotonic();STATE['started']=stamp();save()
    build=json.loads((ROOT/'build.json').read_text());assert build['status']=='compiled_self_tests_passed_trace_equivalence_pending'
    settings={m:json.loads((ROOT/(m+'-settings.json')).read_text()) for m in ('smollm17','qwen7b')}
    for model in settings:
        gate=json.loads((ROOT/(model+'-gate.json')).read_text())
        execute(settings[model],gate,'baseline',model+'-equivalence-gate',
                ROOT/'gates'/(model+'.jsonl.gz'),ROOT/(model+'-expected.json'),180)
    write_json(ROOT/'equivalence.json',dict(time=stamp(),status='passed',
        tests='both Stage540 baselines: all measured statistics, whole-run cycles and layout SHA exactly equal'))
    event('EQUIVALENCE_PASSED')
    for model in settings:
        p=ROOT/'gates'/(model+'.jsonl.gz')
        assert p.resolve().is_relative_to((ROOT/'gates').resolve())
        p.unlink() # Only uploaded RAM copies; original validated Windows samples remain.
    for model,s in settings.items():
        full=dict(s['plan']['full']);full.update(model=model,unit='full',warmup_layers=None)
        for case in CASES:
            execute(s,full,case,model+'-full-'+case)
        # Fixed order, selected without observing timing results.
        for unit in s['plan']['units']:
            cache,request=prepare_cache(s,unit)
            for warm in (1,4):
                for case in CASES:
                    if time.monotonic()-started>72*3600:raise TimeoutError('campaign 72 hour cap')
                    execute(s,make_job(s,unit,warm),case,f'{model}-{unit["name"]}-w{warm}-{case}',cache if warm==1 else None)
            wait_archived(cache,request)
    STATE.update(status='all_cases_validated_pending_local_aggregate',current=None,finished=stamp());save()
    event('ALL_CASES_VALIDATED',formal_cases=sum(not x['gate'] for x in STATE['completed']))

if __name__=='__main__':
    try:main()
    except BaseException as exc:
        STATE.update(status='failed',error=repr(exc),finished=stamp());save();event('FAILED',error=repr(exc))
        raise
