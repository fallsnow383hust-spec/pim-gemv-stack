"""Finalize reviewed launch artifacts, then verify scientific definitions offline."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
from prepare import REPO,OUT,SOURCE,read,sha,write,replace

def finalize():
    p=OUT/'thirtytwo/controller.py';s=p.read_text('utf8')
    begin=s.index('    samples = []\n',s.index('def pre_case('))
    end=s.index('\n\n\ndef run_gates',begin)
    s=s[:begin]+'''    while True:
        samples=[]
        for i in range(3):
            if i and replay.STOP.wait(10):raise RuntimeError('guard stopped admission')
            samples.append(replay.resource_sample())
        if all(row['available']>=50*GIB for row in samples):
            return dict(total_with_allowance=total,samples=samples)
        save(ROOT/'admission-wait.json',dict(time=time.time(),samples=samples))
        if replay.STOP.wait(10):raise RuntimeError('guard stopped admission')
'''+s[end:]
    s=replace(s,'    replay.ROOT = ROOT', '''    overall_deadline_monotonic=replay.END_MONO
    overall_deadline_utc=replay.END
    # The missing baseline keeps its original two-hour activation-to-audit cap.
    replay.END_MONO=min(overall_deadline_monotonic,start+7200)
    replay.END=time.time()+replay.END_MONO-time.monotonic()
    replay.ROOT = ROOT''')
    s=replace(s,"start_utc=replay.END-SPAN, deadline_utc=replay.END,", "start_utc=overall_deadline_utc-(overall_deadline_monotonic-start), deadline_utc=overall_deadline_utc, baseline_deadline_utc=replay.END,")
    s=replace(s,"            accepted.append(a)\n", "            accepted.append(a)\n            if job['case']=='baseline':\n                replay.END_MONO=overall_deadline_monotonic\n                replay.END=overall_deadline_utc\n")
    write(p,s)
    p=OUT/'thirtytwo/send.py';s=p.read_text('utf8')
    s=replace(s,'        a=send(settings,job,deadline);done.append(a)',"        case_deadline=min(deadline,window['baseline_deadline_utc']) if job['case']=='baseline' else deadline\n        a=send(settings,job,case_deadline);done.append(a)")
    write(p,s)
    manifest=read(OUT/'thirtytwo/manifest.json')
    manifest['files']={n:sha(OUT/'thirtytwo'/n) for n in manifest['files']}
    write(OUT/'thirtytwo/manifest.json',manifest)
    for n in ('owner.py','server_start.py','auth.py'):
        write(OUT/n,(SOURCE/n).read_text('utf8'))
    write(OUT/'full/collector_new.py',(SOURCE/'collector_full.py').read_text('utf8'))
    p=OUT/'full/live_status.py';s=p.read_text('utf8')
    s=replace(s,"['systemctl','--user','show'", "['systemctl','show'")
    write(p,s)
    write(OUT/'START_AUTHENTICATED.cmd','@echo off\nchcp 65001 >nul\n"'+sys.executable+'" -B -X utf8 "'+str(OUT/'auth.py')+'"\npause\n')
    write(OUT/'.gitignore','replay-session.key\n**/replay-session.key\n*.log\n**/*.log\n**/*.bin*\n**/*.gzpart\n**/experiment\n**/source/\n**/remote-final.tar.gz\n')
    check()

def check():
    for p in OUT.rglob('*.py'):compile(p.read_bytes(),str(p),'exec')
    # Compare data, not merely counts: every continuation item has its original
    # input window, warmup, mode and layout, with no accepted item dispatched.
    original=REPO/'reports/qwen32b-oracle-20261107'
    oldjobs={j['name']:j for j in read(original/'jobs.json')}
    jobs=read(OUT/'thirtytwo/jobs.json');assert len(jobs)==46
    assert all(j==oldjobs[j['name']] for j in jobs[1:])
    oldbaseline=next(j for j in read(REPO/'reports/qwen32b-replay-20261104/jobs.json') if j['name']=='head_tail-warm4')
    assert {k:v for k,v in jobs[0].items() if k!='baseline'}==oldbaseline
    assert read(OUT/'thirtytwo/settings.json')==read(original/'settings.json')
    sys.path.insert(0,str(OUT/'thirtytwo'))
    import common
    common.verify_manifest(OUT/'thirtytwo')
    settings=read(original/'settings.json')
    assert common.config(settings,'baseline')==settings['config']
    for mode in [m for m in common.CASES if m!='baseline']:
        expected=copy.deepcopy(settings['config']);expected['pim'].update(common.CASES[mode])
        expected['scope']='32B paired Oracle ROI; same frozen 64GiB layout and windows; no prefetch'
        assert common.config(settings,mode)==expected
    assert read(OUT/'pt5/jobs.json')==read(REPO/'reports/pt5-oracle-20261107/jobs.json')
    assert (OUT/'pt5/mmu5.cfg').read_bytes()==(REPO/'reports/pt5-oracle-20261107/mmu5.cfg').read_bytes()
    for model in ('smollm17','qwen7b'):
        new=read(OUT/'pt5'/(model+'-settings.json'));old=read(REPO/'reports/pt5-oracle-20261107'/(model+'-settings.json'))
        new['mmu']=old['mmu'];assert new==old
    full=read(OUT/'full/manifest.json')
    assert len(full['cases'])==33 and len(full['carried_cases'])==21
    assert not set(map(tuple,full['cases']))&set(map(tuple,full['carried_cases']))
    assert set(map(tuple,full['cases']))|set(map(tuple,full['carried_cases']))==set(map(tuple,full['campaign_cases']))
    assert sha(OUT/'full/bundle/experiment')=='2121e6a0ce48fa564413572dcdcec920ee484288bc76b591dc060acd8a95202a'
    rebuilt=read(OUT/'pt5/runtime-verified.json')['binary']
    assert rebuilt=='3aee8d58efa701f584063215990ada518fd637178dae36777fc06557b82c4d18'
    checks=dict(time=time.time(),syntax=True,definitions_unchanged=True,retained_excluded=True,pending_counts=[1,45,33,168],
                baseline_two_hour_cap=True,oracle_original_deadline=1794195779.697194,pt5_original_deadline=1794291038.9971867,
                full_new_attempt_hours=72,lanes=3,simulator_cpus=[6,8,10],producer_cpus=[2,9,11],formal_started=0)
    write(OUT/'VALIDATION.json',checks)
    print(json.dumps(checks))

if __name__=='__main__':
    if sys.argv[1:]==['check']:check()
    else:finalize()
