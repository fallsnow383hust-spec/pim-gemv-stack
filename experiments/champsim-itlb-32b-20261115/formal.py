"""Execute the matched four-level ITLB 32B pair, one simulator at a time."""
import json
import os
from pathlib import Path
import sys
import time
import traceback

from prepare import ROOT, HIST, SIM, CFG, PIPE, GIB, available, check, monitored, read, save, sha


TRACE = Path('/dev/shm/pim-neighborhood-speedup-20261111/layer001-warm1.jsonl.gz')
INPUT_SHA = 'b37d9ce9a0dcc418a977dbf198bee738eb6164fa8aec98f52b443c24f490d8aa'
RUN_UNIT = 'pim-itlb32b-formal-20261115-v2.service'
CASES = [('baseline',PIPE),('neighborhood',ROOT/'neighborhood.json')]


def process_sample(pid):
    """Read optional /proc counters independently; access can change as a child exits."""
    proc = Path('/proc') / str(pid)
    def optional(name):
        try:
            return (proc/name).read_text()
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            return ''
    values = {}
    for line in optional('status').splitlines():
        if line.startswith('VmRSS:'):
            values['rss'] = int(line.split()[1])*1024
            break
    fields = optional('stat').rsplit(')',1)[-1].split()
    if len(fields) > 12:
        values['cpu_ticks'] = int(fields[11])+int(fields[12])
    for line in optional('io').splitlines():
        if line.startswith('rchar:'):
            values['read_chars'] = int(line.split()[1])
            break
    return values


def verify_memory_balance(summary, *, expect_pte=True):
    h=summary['memory_hierarchy']
    # Each new cache-line transaction can accept more logical data requests.
    # issue_data counts them in data_merges; take_data_completed returns every token.
    check(h['pte_issued']==h['pte_completed'] and (h['pte_issued']>0)==expect_pte, 'PTE transaction balance')
    check(h['data_issued']+h['data_merges']==h['data_completed']==summary['data_responses'],
          'logical data response balance')


def accepted_metrics(summary, mode, *, resources=None, itlb=None, expect_pte=True):
    if resources is None:
        resources = dict(l1_mshrs=8, stlb_mshrs=16, pending_queue=4, walkers=4, page_table_levels=4)
    if itlb is None:
        itlb = [128, 8, 1, 4, 1]
    measured = summary['measurement']
    layout = summary['physical_layout']
    fetch = summary['instruction_translation']
    check(summary['status']=='passed' and summary['instructions']==summary['retired']==27121567, 'full ROI')
    check(measured['warmup_instructions']==19027196 and measured['instructions']==measured['retired']==8094371,
          'warmup/measurement boundary')
    check(measured['pim_instructions']==measured['pim_isa']['completed']==476160,'measured PIM work')
    check(layout['data_pages']==15652692 and layout['page_table_levels']==resources['page_table_levels']
          and layout['instruction_pages']==fetch['code_pages']>0, 'code/data inventory')
    check(summary['mmu_resources']==resources,
          'shared MMU resources')
    check([fetch[k] for k in ('itlb_entries','itlb_ways','itlb_latency','itlb_mshrs','itlb_ports')]==itlb,
          'ITLB configuration')
    check(summary['mmu_final_occupancy']==[0]*5 and fetch['final_itlb_mshrs']==0,'undrained MMU')
    check(measured['prefetch']['issued']==0,'prefetch unexpectedly issued')
    for window in (summary, measured):
        check(window['translation_requests']==window['translation_responses']
              and window['data_requests']==window['data_responses'],'data or translation balance')
        i = window['instruction_translation']
        check(i['requests']==i['completed']==i['hits']+i['misses'] and i['requests']>0,'ifetch balance')
        check(window['neighborhood']['enabled']==(mode=='neighborhood'),'mode')
    n = measured['neighborhood']
    check(n['updates']>0 and n['faults']==0 if mode=='neighborhood' else n['updates']==0,'neighborhood behavior')
    verify_memory_balance(summary, expect_pte=expect_pte)
    return dict(cycles=measured['cycles'],retired=measured['retired'],pim=measured['pim_instructions'],
                layout_sha256=layout['layout_sha256'],inventory_sha256=layout['inventory_sha256'],
                data_pages=layout['data_pages'],code_pages=fetch['code_pages'],measurement_ifetch=measured['instruction_translation'],
                mmu=measured['mmu'],neighborhood=n,cycle_partition=measured['cycle_partition'])


def recover_baseline(prior, contract):
    prior_result = read(prior/'formal-result.json')
    check(prior_result['status']=='failed' and not prior_result['accepted']
          and len(prior_result['cases'])==1, 'prior campaign is not an interrupted baseline')
    row=prior_result['cases'][0]
    check(row['case']=='baseline' and row['status']=='failed' and 'PermissionError' in prior_result['traceback']
          and f"/proc/{row['pid']}/io" in prior_result['traceback'], 'unexpected prior stop reason')
    for key in ('source_commit','binary_sha256','input_sha256','cfg_sha256'):
        check(prior_result[key]==contract[key], 'prior provenance mismatch: '+key)
    check(tuple(prior_result['trace_identity'])==tuple(contract['trace_identity']), 'prior input identity')
    check(row['min_mem_available']>=32*GIB and row['min_disk_free']>=32*GIB, 'prior resource samples')
    path=prior/'formal-baseline/output.json'
    output_sha=sha(path)
    check(output_sha=='10c0526e76063836f9dea79194afaa160d25d7052059ce4305732ced8784d530',
          'previously inspected baseline output has changed')
    summary=read(path)['summary']
    log=(path.parent/'sim.log').read_text().splitlines()
    check(log and json.loads(log[-1])==summary, 'simulator stdout disagrees with full saved output')
    metrics=accepted_metrics(summary,'baseline')
    return dict(row,status='accepted',retained=True,metrics=metrics,output_sha256=output_sha,
                previous_report=str(prior/'formal-result.json'),output=str(path),
                simulator_returncode=None,acceptance='complete passed output and matching final stdout; prior controller did not capture exit status')


def main(retain_baseline=False, official5=False):
    (ROOT/'formal.once').open('x').close()
    build = read(ROOT/'build-result.json')
    sim, cfg, cases = SIM, CFG, CASES
    unit = 'pim-itlb32b-formal-20261115-r1.service' if retain_baseline else RUN_UNIT
    expected = {}
    scope = 'four-level shared I/D STLB'
    if official5:
        check(not retain_baseline, 'official-reference pair requires its own baseline')
        sim = ROOT/'build/pim_ooo'
        cfg = ROOT/'champsim_mmu_5level_itlb_official_reference.cfg'
        cases = [('baseline', ROOT/'baseline.json'), ('neighborhood', ROOT/'neighborhood.json')]
        unit = 'pim-itlb32b-official5-formal-20261115.service'
        scope = 'five-level shared I/D STLB, mapped ChampSim single-core example'
        expected = dict(resources=dict(l1_mshrs=8, stlb_mshrs=16, pending_queue=16, walkers=4, page_table_levels=5),
                        itlb=[64, 4, 1, 8, 2])
    check(build['accepted'] and sha(sim)==build['binary_sha256'] and sha(cfg)==build['cfg_sha256'],'build identity')
    for (name,file) in cases:
        check(sha(file)==build[name+'_sha256'],'pipeline identity: '+name)
    off,on = (read(file) for _,file in cases)
    off['neighborhood']['enabled']=True
    check(off==on,'mode configs differ beyond neighborhood enable')
    job,receipt = read(HIST/'job.json'),read(HIST/'input-receipt.json')
    check(receipt['accepted'] and job['name']=='layer-001-warm1'
          and all(job.get(k)==v for k,v in receipt['job'].items()), 'ROI job')
    check((job['begin'],job['end'],job['warmup_begin'],job['expected_pim'])
          ==(535946479,544040850,516919283,476160), 'ROI bounds')
    check(sha(TRACE)==receipt['compressed_sha256']==INPUT_SHA and TRACE.stat().st_size==receipt['compressed_bytes'],
          'input differs from accepted ROI')
    trace_identity=(TRACE.stat().st_dev,TRACE.stat().st_ino,TRACE.stat().st_size,TRACE.stat().st_mtime_ns)
    cgroup_text=Path('/proc/self/cgroup').read_text().strip().split('::')[-1]
    cg=Path('/sys/fs/cgroup')/cgroup_text.lstrip('/')
    check(cg.name==unit and (cg/'memory.swap.max').read_text().strip()=='0','formal unit or swap limit')
    env=dict(os.environ, PIM_HOST_INSTRUCTION_LIMIT='27121567',PIM_HOST_ASYNC_TRACE='0',
             PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    os.nice(10)
    result=dict(accepted=False,status='preparing',scope='32B layer-001/warm1, '+scope,
                input_sha256=INPUT_SHA,binary_sha256=build['binary_sha256'],source_commit=build['source_commit'],
                cfg_sha256=sha(cfg),trace_identity=trace_identity,cases=[])
    try:
        modes=cases
        if retain_baseline:
            prior=ROOT.parent/'itlb32b-pair-20261115-v2'
            check(ROOT!=prior and not (prior/'formal-neighborhood').exists(),'original campaign already ran neighborhood')
            result['cases'].append(recover_baseline(prior,result))
            save(ROOT/'formal-result.json',result)
            modes=cases[1:]
        for mode,pipeline in modes:
            # Keep a completed first case if the second needs to wait for resources.
            while True:
                mem,disk=available()
                if mem>=50*GIB and disk>=33*GIB:
                    break
                save(ROOT/'formal-state.json',dict(status='waiting_resources',case=mode,mem_available=mem,
                                                   disk_free=disk,time=time.time()))
                time.sleep(5)
            t=TRACE.stat()
            check((t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns)==trace_identity,'ROI input changed')
            folder=ROOT/('formal-'+mode)
            folder.mkdir()
            output=folder/'output.json'
            cmd=['taskset','-c','6',str(sim),str(pipeline),str(cfg),str(TRACE),str(output)]
            row=dict(case=mode,status='running',started=time.time(),command=cmd,
                     start_mem_available=mem,start_disk_free=disk,peak_rss=0,samples=0)
            result['cases'].append(row)
            result['status']='running'
            def state():
                save(ROOT/'formal-state.json',dict(row,time=time.time()))
            def started(proc):
                row.update(pid=proc.pid,start_ticks=int(Path(f'/proc/{proc.pid}/stat').read_text().rsplit(')',1)[1].split()[19]))
                save(ROOT/'formal-result.json',result)
                state()
            def sample(proc,mem,disk):
                row['samples']+=1
                row['min_mem_available']=min(row.get('min_mem_available',mem),mem)
                row['min_disk_free']=min(row.get('min_disk_free',disk),disk)
                check(int((cg/'memory.swap.current').read_text())==0,'simulation swapped')
                counters=process_sample(proc.pid)
                row['peak_rss']=max(row['peak_rss'],counters.pop('rss',0))
                row.update(counters)
                if row['samples']%20==1:
                    state()
            monitored(cmd,folder/'sim.log',cwd=folder,env=env,monitor=sample,on_start=started,timeout=7200)
            row['metrics']=accepted_metrics(read(output)['summary'],mode,**expected)
            row.update(status='accepted',simulator_returncode=0,output_sha256=sha(output),seconds=time.time()-row['started'])
            save(ROOT/'formal-result.json',result)
        b,n=[c['metrics'] for c in result['cases']]
        check(all(b[k]==n[k] for k in ('retired','pim','layout_sha256','inventory_sha256','data_pages','code_pages')),
              'cross-case layout or work mismatch')
        result.update(accepted=True,status='completed',baseline_cycles=b['cycles'],neighborhood_cycles=n['cycles'],
                      speedup=b['cycles']/n['cycles'],cycle_reduction_fraction=1-n['cycles']/b['cycles'])
    except BaseException:
        if result['cases'] and result['cases'][-1]['status']=='running':
            result['cases'][-1]['status']='failed'
        result.update(status='failed',traceback=traceback.format_exc())
        raise
    finally:
        result['updated']=time.time()
        save(ROOT/'formal-result.json', result)
        save(ROOT/'formal-state.json',{k:v for k,v in result.items() if k!='cases'})


if __name__=='__main__':
    try:
        check(sys.argv[1:] in ([],['--retain-baseline'],['--official-five']), 'usage: formal.py [--retain-baseline | --official-five]')
        main(retain_baseline=sys.argv[1:]==['--retain-baseline'], official5=sys.argv[1:]==['--official-five'])
    except BaseException:
        if not (ROOT/'formal-result.json').exists():
            save(ROOT/'formal-state.json',dict(status='failed',traceback=traceback.format_exc(),time=time.time()))
        raise
