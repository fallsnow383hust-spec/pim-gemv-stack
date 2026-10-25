"""Read-only metadata audit for a possible full 28-layer 8+8 recapture."""
import json, pathlib, sys, time
BASE=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
sys.dont_write_bytecode=True
sys.path.insert(0,str(BASE/'stage534-validation-r1/stage534-split-pim-v1-driver-source'))
import linux_gate

def small(p):
    assert p.stat().st_size < 2*1024**2
    return json.loads(p.read_text())

out=dict(at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),resources=linux_gate.resources(BASE),sources={})
for name in ('deepseek15-long-w8-m32-v1','deepseek15-pilot-v2','stage523-deepseek-short-v1/capture-7l-w8-m8'):
    p=BASE/name;conv=small(p/'conversion.json');cap=small(p/'capture-check.json')
    row=dict(total_instructions=conv['total_instructions'],pim_instructions=conv['pim_instructions'],
             decode_windows=len(conv['decode_windows']),native_capture_bytes=cap['trace_bytes'])
    for filename in ('native.jsonl.gz','mixed-v12.jsonl.gz'):
        f=p/filename;row[filename]=dict(exists=f.exists(),bytes=f.stat().st_size if f.exists() else None)
    for filename in ('capture-resource.txt','conversion-resource.txt'):
        f=p/filename;assert f.stat().st_size<32768
        row[filename]=f.read_text()
    out['sources'][name]=row
old=out['sources']['deepseek15-long-w8-m32-v1']
# Deleted mixed bytes are recorded in Stage524's preserved input metadata.
meta=small(BASE/'stage524-hierarchical-oracle-v1/input-metadata-before.json')
oldmixed=meta[str(BASE/'deepseek15-long-w8-m32-v1/mixed-v12.jsonl.gz')]['bytes']
target=605019112
estimates=[]
for name,row in out['sources'].items():
    mixed=oldmixed if name=='deepseek15-long-w8-m32-v1' else row['mixed-v12.jsonl.gz']['bytes']
    ratio=target/row['total_instructions']
    estimates.append(dict(reference=name,ratio=ratio,native_gib=row['native_capture_bytes']*ratio/1024**3,
                          mixed_gib=mixed*ratio/1024**3,total_gib=(row['native_capture_bytes']+mixed)*ratio/1024**3))
out['estimate']=dict(target_historical_instruction_reference=target,projections=estimates,
    note='New capture count and compression may differ; these are planning projections, not guaranteed sizes.',
    proposed_new_storage_cap_gib=40,proposed_native_cap_gib=12,proposed_mixed_cap_gib=26,
    proposed_cumulative_stage518_cap_gib=55,proposed_disk_reserve_gib=115,
    unchanged_mem_available_reserve_gib=16,unchanged_process_tree_rss_cap_gib=12,
    unchanged_process_swap_bytes=0,approved=False)
out['proposed_runtime_hours']=dict(capture=[.5,1.5],conversion=[3,5],validation=[.25,.75],
    replay='calibrate from Stage534 pilot; historical old-model 1.5-2 hours per case is not a bound')
out['tools']={}
for rel in ('stage513-build-v1/stage513-reference','stage513-build-v1/llama-build/stage513-decode',
            'stage513-source-v1/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so',
            'deepseek15-model/DeepSeek-R1-Distill-Qwen-1.5B-BF16.gguf'):
    p=BASE/rel;out['tools'][rel]=dict(exists=p.is_file(),bytes=p.stat().st_size if p.is_file() else None)
print(json.dumps(out,indent=2))
