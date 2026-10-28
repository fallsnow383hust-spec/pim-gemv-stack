"""Guarded all-matrix/all-token functional replay; never reports cycle speedup."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import queue

import guard
from guard import write_json, stamp, STOP, pid_info
import model_inventory

ROOT=Path(__file__).resolve().parent
CAMPAIGN=ROOT.parent
CPUS=queue.Queue()
for cpu in (8,10):CPUS.put(cpu)
_snapshot=guard.snapshot
_guard_reason=guard.guard_reason


def combined_snapshot(root,pgid=None):
    s=_snapshot(root,pgid)
    # The full-model ChampSim controller predates this lightweight probe.
    # Include its still-identical process groups in this aggregate admission.
    groups=set()
    for p in (CAMPAIGN/'runs').glob('full-model-*/launch.json'):
        j=json.loads(p.read_text());old=j['identity']
        try:
            now=pid_info(old['pid'])
            if (now['start_ticks']==old.get('start_ticks') and
                now['pgid']==now['sid']==old['pid']):groups.add(old['pid'])
        except (FileNotFoundError,ProcessLookupError):pass
    foreign=[]
    if groups:
        for p in Path('/proc').iterdir():
            if not p.name.isdigit():continue
            try:
                i=pid_info(int(p.name))
                if i['pgid'] in groups and i['sid']==i['pgid']:foreign.append(i)
            except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    s['full_trace_processes']=foreign
    s['combined_rss']+=sum(i['rss'] for i in foreign)
    s['combined_swap']+=sum(i['swap'] for i in foreign)
    return s


def combined_reason(s):
    reason=_guard_reason(s)
    if reason:return reason
    if sum(p.stat().st_size for p in CAMPAIGN.rglob('*') if p.is_file())>=512*1024**2:
        return 'combined_Stage539_new_storage_512MiB'
    return None


guard.snapshot=combined_snapshot
guard.guard_reason=combined_reason


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def execute(spec):
    cpu=CPUS.get()
    try:
        out=ROOT/'results'/(spec['name']+'.jsonl')
        result=guard.run(ROOT,spec['name'],['taskset','-c',str(cpu),str(ROOT/'tlb_stream'),
            str(ROOT/spec['input']),spec['layout'],str(spec['page_shift']),'2',str(out)],timeout=3*3600)
        contract=json.loads((ROOT/(spec['model']+'-contract.json')).read_text())
        records=[json.loads(l) for l in out.read_text().splitlines()]
        assert len(records)==2*contract['gemv_calls_per_token']
        totals=[]
        for token in range(2):
            subset=[r for r in records if r['token']==token]
            assert [r['matrix'] for r in subset]==[a['name'] for a in contract['matrices']]
            t={k:sum(r[k] for r in subset) for k in ('pim_instructions','requests','matrix_requests',
                                                  'vector_requests','l1_misses','stlb_misses')}
            assert t['pim_instructions']==contract['pim_instructions_per_token']
            assert t['requests']==t['matrix_requests']+t['vector_requests']
            assert 0<=t['stlb_misses']<=t['l1_misses']<=t['requests']
            t.update(token=token,l1_miss_per_1000_pim=1000*t['l1_misses']/t['pim_instructions'],
                     stlb_miss_per_1000_pim=1000*t['stlb_misses']/t['pim_instructions'],
                     l1_miss_ratio=t['l1_misses']/t['requests'],stlb_miss_per_request=t['stlb_misses']/t['requests'])
            totals.append(t)
        return dict(**spec,status='passed',cpu=cpu,process_seconds=result['seconds'],
                    counts_sha256=sha(out),totals=totals,
                    note='serial functional TLB events, not independent walks or cycle loss')
    finally:CPUS.put(cpu)


def main():
    assert not (ROOT/'functional-state.json').exists(),'do not overwrite previous experiment'
    write_json(ROOT/'functional-state.json',dict(time=stamp(),status='building'))
    guard.run(ROOT,'compile',['taskset','-c','8','g++','-O3','-std=c++17','-Wall','-Wextra','-Werror',
                             str(ROOT/'tlb_stream.cc'),'-o',str(ROOT/'tlb_stream')],timeout=180)
    guard.run(ROOT,'independent-tests',['taskset','-c','8','python3','-B',str(ROOT/'test_stream.py'),
                                       str(ROOT/'tlb_stream'),str(ROOT)],timeout=180)
    tests=json.loads((ROOT/'functional-test-results.json').read_text());assert tests['status']=='passed'
    specs=model_inventory.main(ROOT)
    # Admit all sizes early. This is an ordering choice, not result-based selection.
    order={'qwen32b':0,'llama405b':1,'qwen72b':2}
    specs.sort(key=lambda s:(s['layout']!='column',s['page_shift']!=12,order[s['model']]))
    (ROOT/'results').mkdir(exist_ok=False)
    write_json(ROOT/'functional-plan.json',dict(time=stamp(),cases=specs,planned=12,
        binary_sha256=sha(ROOT/'tlb_stream'),source_sha256=sha(ROOT/'tlb_stream.cc'),
        concurrency=2,cpus=[8,10],max_seconds_per_case=10800,
        timing_model=False,not_sampled=True,whole_campaign_storage_mib=512,
        aggregate_rss_gib_including_real_trace=8,available_memory_gib=32,disk_reserve_gib=115,
        instructions='Generate every PIM tile of every dense matrix for two full tokens. Never reset TLB between matrices or tokens.'))
    rows=[]
    write_json(ROOT/'functional-state.json',dict(time=stamp(),status='running',completed=rows,planned=12))
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(execute,s) for s in specs]
        try:
            for f in concurrent.futures.as_completed(futures):
                rows.append(f.result())
                write_json(ROOT/'functional-state.json',dict(time=stamp(),status='running',completed=rows,planned=12))
        except Exception:
            STOP.set()
            for f in futures:f.cancel()
            raise
    write_json(ROOT/'functional-results.json',dict(time=stamp(),status='passed',results=rows))
    write_json(ROOT/'functional-state.json',dict(time=stamp(),status='passed',completed=rows,planned=12))


if __name__=='__main__':
    try:main()
    except Exception as exc:
        STOP.set();write_json(ROOT/'functional-failure.json',dict(time=stamp(),error=repr(exc)));raise
