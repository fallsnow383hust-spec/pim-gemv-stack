"""Run the three nested capacities on the accepted 32B native seven-window sample."""
import hashlib
import os
from pathlib import Path
import shlex
import sys
import time
import traceback

HERE=Path(__file__).resolve().parent
BASE=Path('/tmp/pim-four-compute-strata-20261116-v1')
SHARED=Path('/tmp/pim-four-oracle-shared-20261117')
PRIOR=Path('/tmp/pim-four-oracle-b-20261117')
sys.path.extend([str(SHARED),str(BASE)])
from ptw_capacity import BOUND, CONTROL, CASES, CAPACITIES, metrics, write_config
from ram_workspace import GIB, HostMemoryReserveReached, available_memory, check, enter, monitored, read, save, timestamp
from strata_campaign import BIN, PIPE, HASHES, reference_jobs, inspect_case, sha
from strata_feed import feed
from oracle_worker import HOST_ENV, GATE

UNIT='pim-ptw-capacity-32b-20261117'
CONTROL_CFG=Path('/tmp/pim-qwen32b-full64-20261117/mshr-release.cfg')
ORDER=('walkers-queue-pte','walkers','walkers-queue')
WINDOWS=('layer-001','layer-011','layer-032','layer-053','layer-064','head_tail','entry')
ENV={**os.environ,**HOST_ENV,'PIM_HOST_ASYNC_TRACE':'0','PIM_HOST_TYPED_TRACE':'0'}


def wait_for_space(window,case):
    while available_memory()<33*GIB:
        save(HERE/'state.json',dict(status='waiting_for_capacity',window=window,case=case,
                    time=timestamp(),available=available_memory(),needed=33*GIB))
        time.sleep(10)


def pilot(cg,configs):
    folder=HERE/'short';folder.mkdir(exist_ok=True)
    ref=None
    report={}
    for variant in (CONTROL,*ORDER):
        cfg=configs[variant];out=folder/(variant+'.json')
        monitored([BIN,PIPE,cfg,GATE,out],folder/(variant+'.log'),cg,timeout=300,env=ENV,reserve_bytes=16*GIB)
        s=read(out)['summary']
        if ref is None:ref=s
        check(s['measurement']['retired']==15872 and s['measurement']['warmup_instructions']==512,'incorrect short trace')
        report[variant]=dict(config_sha256=sha(cfg),metrics=metrics(s,ref,variant),output_sha256=sha(out))
    save(HERE/'short.json',dict(status='passed',formal=False,cases=report))


def run():
    check(HERE==Path('/tmp')/UNIT,'wrong private workspace')
    cg=enter(UNIT)
    check(os.sched_getaffinity(0)=={14} and (cg/'memory.max').read_text().strip()==str(20*GIB),'resource envelope')
    check(sha(BIN)==HASHES[BIN] and sha(PIPE)==HASHES[PIPE],'frozen binary or pipeline differs')
    old=read(PRIOR/'oracle.json')['accepted']
    frozen=read(HERE/'controls32.json');jobs=reference_jobs()
    cases={}
    for n in WINDOWS:
        name=n+'-warm1';ref=PRIOR/old[name+'/'+CONTROL]['attempt'];row=frozen[name]
        check(sha(ref/'output.json')==row['output_sha256'] and
              read(ref/'input.json')['submitted_sha256']==row['input_sha256'],'changed accepted control '+name)
        cases[name]=ref
    configs={k:write_config(CONTROL_CFG,k,HERE) for k in (CONTROL,*ORDER)}
    state=HERE/'campaign.json'
    record=read(state) if state.exists() else dict(start=timestamp(),accepted={},interruptions=[])
    if not (HERE/'short.json').is_file():pilot(cg,configs)
    for n in WINDOWS:
        name=n+'-warm1';job=jobs[name];ref=cases[name]
        original=read(ref/'output.json')['summary']
        for variant in ORDER:
            key=name+'/'+variant
            if key in record['accepted']:
                prev=record['accepted'][key]
                check(sha(HERE/prev['attempt']/'output.json')==prev['output_sha256'],'previous result changed')
                continue
            while key not in record['accepted']:
                wait_for_space(name,variant)
                folder=HERE/'attempts'/name/variant/str(time.time_ns());folder.mkdir(parents=True)
                save(HERE/'state.json',dict(status='running',window=name,case=variant,
                     accepted=len(record['accepted']),attempt=str(folder.relative_to(HERE)),time=timestamp()))
                cfg=configs[variant]
                simulator=['env',*(k+'='+v for k,v in HOST_ENV.items()),str(BIN),str(PIPE),str(cfg),'-',str(folder/'output.json')]
                producer=[sys.executable,'-B',str(HERE/'run32.py'),'feed',name,str(folder)]
                cmd=['/bin/bash','-o','pipefail','-c',shlex.join(producer)+' | '+shlex.join(simulator)]
                env={**ENV,'PIM_HOST_INSTRUCTION_LIMIT':str(job['end']-job['warmup_begin'])}
                try:
                    runtime=monitored(cmd,folder/'sim.log',cg,env=env,state=folder/'runtime.json',
                          label=key,reserve_bytes=16*GIB,timeout=float('inf'))
                    source=read(folder/'input.json')
                    check(source==read(ref/'input.json'),'paired trace, normalization or ROI differs')
                    s=read(folder/'output.json')['summary']
                    walkers,queue,_=CAPACITIES[variant]
                    inspect_case(folder,job,original['physical_layout']['layout_sha256'],
                          l1_mshrs=BOUND,stlb_mshrs=BOUND,pending_queue=queue,walkers=walkers)
                    row=dict(attempt=str(folder.relative_to(HERE)),time=timestamp(),metrics=metrics(s,original,variant),
                          input_sha256=source['submitted_sha256'],output_sha256=sha(folder/'output.json'),
                          control_sha256=frozen[name]['output_sha256'],config_sha256=sha(cfg),runtime=runtime)
                    save(folder/'accepted.json',row)
                    record['accepted'][key]=row
                except HostMemoryReserveReached as exc:
                    item=dict(key=key,time=timestamp(),available=exc.available,attempt=str(folder.relative_to(HERE)))
                    save(folder/'interruption.json',item);record['interruptions'].append(item)
                    time.sleep(20)
                except Exception:
                    save(folder/'failure.json',dict(time=timestamp(),error=traceback.format_exc()))
                    raise
                finally:save(state,record)
    control=sum(frozen[n+'-warm1']['weight']*frozen[n+'-warm1']['cycles'] for n in WINDOWS)
    totals={v:sum(frozen[n+'-warm1']['weight']*record['accepted'][n+'-warm1/'+v]['metrics']['cycles'] for n in WINDOWS) for v in CASES}
    save(HERE/'state.json',dict(status='completed',accepted=len(record['accepted']),time=timestamp(),
         sampled_control_cycles=control,sampled_cycles=totals,speedup_vs_mshr_release={v:control/t for v,t in totals.items()}))


if __name__=='__main__':
    if sys.argv[1:2]==['feed']:
        name=sys.argv[2];target=Path(sys.argv[3]).resolve()
        check(target.parent.parent==HERE/'attempts'/name and name in {w+'-warm1' for w in WINDOWS}
              and target.parent.name in CASES and target.name.isdecimal(),'unexpected feed destination')
        feed(name,source_dir=BASE,evidence_dir=target)
    else:
        try:run()
        except Exception:
            save(HERE/'state.json',dict(status='failed',time=timestamp(),error=traceback.format_exc()))
            raise
