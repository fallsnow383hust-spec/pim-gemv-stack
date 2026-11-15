"""Run the independent, drained 32B leaf-wait control and release comparisons."""
import argparse
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sys
import time
import traceback

from analyze import analyze


ROOT = Path(__file__).resolve().parent
FIVE = ROOT.parent/'itlb32b-official5-20261115-v1'
FOUR = ROOT.parent/'itlb32b-pair-20261115-v2'
FOUR_RECOVERED = ROOT.parent/'itlb32b-pair-20261115-r1'
sys.path.insert(0, str(FIVE))
from formal import TRACE, INPUT_SHA, accepted_metrics, process_sample, verify_memory_balance
from prepare import GIB, HIST, available, check, monitored, read, save, sha


def beijing():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')


def profiles(depth):
    original = FIVE if depth == 5 else FOUR
    pipe = FIVE/'baseline.json' if depth == 5 else FOUR/'source/configs/champsim_pipeline_4level_itlb.json'
    cfg = FIVE/'champsim_mmu_5level_itlb_official_reference.cfg' if depth == 5 else FOUR/'source/configs/champsim_mmu_4level_itlb_8_16.cfg'
    contract = read(original/'build-result.json')
    check(sha(cfg) == contract['cfg_sha256'] and sha(pipe) == contract['baseline_sha256'], 'old control identity')
    base = dict((k,int(v)) for k,v in (line.split() for line in cfg.read_text().splitlines()))
    check(base['model_itlb']==1 and base['l1_mshrs']==8 and base['stlb_mshrs']==16, 'starting resources')
    check(not read(pipe)['neighborhood']['enabled'], 'neighborhood must be disabled')
    binary=ROOT/f'build{depth}/pim_ooo'
    check(sha(binary)==read(ROOT/f'build{depth}.json')['sha256'], 'instrumented binary')
    return original,pipe,base,binary


def config(base, folder, expanded, release):
    settings = dict(base, pwc_leaf_wait_release=int(release))
    if expanded:
        settings.update(l1_mshrs=16, stlb_mshrs=32)
    path=folder/'mmu.cfg'
    path.write_text(''.join(f'{k} {v}\n' for k,v in settings.items()))
    return path


def verify(path, depth, expanded, release, formal):
    s=read(path)['summary']; m=s['measurement']
    base_l1,base_stlb=(16,32) if expanded else (8,16)
    resource=dict(l1_mshrs=base_l1,stlb_mshrs=base_stlb,walkers=4,pending_queue=(16 if depth==5 else 4),page_table_levels=depth)
    itlb=[64,4,1,8,2] if depth==5 else [128,8,1,4,1]
    check(s['mmu_resources']==resource and s['status']=='passed','runtime resources or simulator error')
    if formal:
        accepted_metrics(s,'baseline',resources=resource,itlb=itlb)
    else:
        check(s['retired']==16384 and m['retired']==15872 and m['warmup_instructions']==512, 'small workload')
        verify_memory_balance(s)
    check(m['prefetch']['issued']==0 and not m['neighborhood']['enabled'],'other mechanisms')
    check(m['translation_requests']==m['translation_responses'] and m['data_requests']==m['data_responses'],'balance')
    diag=analyze(path)
    check(diag['detail']['release_on_accept']==release and (diag['detail']['release_count']>0)==release, 'Oracle activity')
    check(sum(row['leaf_requests'] for row in diag['detail']['by_return_source'].values())==m['mmu']['walks'], 'one 4-KiB leaf per walk')
    check(diag['leaf_detached_cycles']>0 if release else diag['leaf_detached_cycles']==0, 'pending handoff')
    return dict(metrics=diag, cfg_sha256=sha(path.parent/'mmu.cfg'), layout_sha256=s['physical_layout']['layout_sha256'],
                inventory_sha256=s['physical_layout']['inventory_sha256'], pim=m['pim_instructions'],pte_refs=m['mmu']['pte_references'])


def run(depth, formal, expanded_pair):
    original,pipe,base,binary=profiles(depth)
    folder=ROOT/(('formal' if formal else 'gate')+str(depth)); folder.mkdir()
    receipt=dict(phase='formal' if formal else 'gate',depth=depth,started=beijing(),cases={},status='preparing',
                 binary_sha256=sha(binary),pipeline_sha256=sha(pipe))
    def state(status,**info):
        save(folder/'state.json',dict(time=beijing(),status=status,**info))
    def archive(): save(folder/'result.json',receipt)
    try:
        env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
        trace=HIST/'gate.jsonl.gz'; cgroup=None
        if formal:
            gate=read(ROOT/f'gate{depth}/result.json'); check(gate['status']=='completed' and gate['binary_sha256']==sha(binary),'no matching gate')
            cgroup=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
            check(cgroup.name==f'pim-leaf-wait-formal{depth}-20261115.service' and (cgroup/'memory.swap.max').read_text().strip()=='0','formal unit')
            prior=FIVE/'formal-result.json'
            while read(prior)['status'] not in ('completed','failed'):
                state('waiting_for_existing_five_level_pair');time.sleep(10)
            ref=FIVE if depth==5 else FOUR_RECOVERED
            original_result=read(ref/'formal-result.json')
            control=next((r for r in original_result['cases'] if r['case']=='baseline' and r['status']=='accepted'),None)
            check(control is not None,'historical original-size control not yet accepted')
            trace=TRACE
            st=trace.stat(); identity=[st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns]
            check(original_result['trace_identity']==identity and original_result['input_sha256']==INPUT_SHA,'input identity')
            receipt['trace_identity']=identity; receipt['input_sha256']=INPUT_SHA
            env.update(PIM_HOST_INSTRUCTION_LIMIT='27121567',PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0')
            old_control=ref/'formal-baseline/output.json'
            check(sha(old_control)==control['output_sha256'],'previous control output changed')
        else:
            old_control=original/'baseline-gate.json'
        previous=read(old_control)['summary']
        for expanded in ([False,True] if expanded_pair else [False]):
            for release in (False,True):
                name=('expanded' if expanded else 'original')+('-release' if release else '-hold')
                if formal:
                    while True:
                        mem,disk=available()
                        if mem>=50*GIB and disk>=33*GIB: break
                        state('waiting_resources',case=name,mem=mem,disk=disk);time.sleep(5)
                    st=trace.stat();check([st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns]==identity,'trace changed')
                case=folder/name;case.mkdir();cfg=config(base,case,expanded,release); output=case/'output.json'
                sample_row={}
                def started(process):
                    ticks=int(Path(f'/proc/{process.pid}/stat').read_text().rsplit(')',1)[1].split()[19]); sample_row.update(pid=process.pid,start_ticks=ticks,started=beijing())
                    state('running',case=name,**sample_row)
                def sample(process,mem,disk):
                    if cgroup: check(int((cgroup/'memory.swap.current').read_text())==0,'simulator swap')
                    sample_row['min_mem']=min(mem,sample_row.get('min_mem',mem));sample_row['min_disk']=min(disk,sample_row.get('min_disk',disk))
                    if int(time.monotonic())//10!=sample_row.get('sample_epoch'):
                        sample_row['sample_epoch']=int(time.monotonic())//10;sample_row.update(process_sample(process.pid));state('running',case=name,**sample_row)
                core='6' if formal else '7'
                monitored(['taskset','-c',core,binary,pipe,cfg,trace,output],case/'sim.log',cwd=case,env=env,on_start=started,monitor=sample,timeout=7200 if formal else 240)
                row=verify(output,depth,expanded,release,formal)
                check(row['layout_sha256']==previous['physical_layout']['layout_sha256'] and row['inventory_sha256']==previous['physical_layout']['inventory_sha256'] and
                      row['pim']==previous['measurement']['pim_instructions'] and row['metrics']['retired']==previous['measurement']['retired'],'matched work and layout')
                if not expanded and not release:
                    m=read(output)['summary']['measurement']; old=previous['measurement']
                    check(m['cycles']==old['cycles'] and all(m['mmu'][k]==old['mmu'][k] for k in ('walks','pte_references','memory_transactions','walker_occupancy_sum')),
                          'off control changed reference behavior')
                receipt['cases'][name]=dict(row,exit_code=0,ended=beijing(),runtime=sample_row);archive()
        cycles=lambda key:receipt['cases'][key]['metrics']['cycles']
        receipt['release_speedup_original']=cycles('original-hold')/cycles('original-release')
        if expanded_pair:
            receipt['release_speedup_expanded']=cycles('expanded-hold')/cycles('expanded-release')
            receipt['expanded_only_speedup']=cycles('original-hold')/cycles('expanded-hold')
            receipt['interaction_saved_cycles']=(cycles('expanded-hold')-cycles('expanded-release'))-(cycles('original-hold')-cycles('original-release'))
        receipt['status']='completed';state('completed')
    except BaseException:
        receipt.update(status='failed',error=traceback.format_exc());state('failed',error=receipt['error']);raise
    finally:
        archive()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase',choices=['gate','formal']);p.add_argument('depth',type=int,choices=[4,5])
    p.add_argument('--original-only',action='store_true'); opt=p.parse_args()
    run(opt.depth,opt.phase=='formal',not opt.original_only)
