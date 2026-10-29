"""One bounded simulation, with producer backpressure and retained failures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from remote_common import ROOT,SERVER,write_json,sha,snapshot,guard,identity,stop,executable_fd,stamp
from validate_case import validate,need

BIN_SHA='a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe'

def case_config(settings,case):
    c=json.loads(json.dumps(settings['config']))
    if case=='pim_l1':c['pim'].update(pim_perfect_l1=True,tlb_oracle_normal_lookup=True)
    elif case=='pim_stlb':c['pim'].update(pim_perfect_stlb=True,tlb_oracle_normal_lookup=True)
    elif case=='pc_role_stride':c['translation_prefetch'].update(policy='pc_role_stride',distance=1)
    elif case!='baseline':raise ValueError(case)
    return c

def run(settings,job,case,label,cache=None,expected_gate=None,seconds=12*3600):
    d=ROOT/'runs'/label;d.mkdir(parents=True,exist_ok=False)
    job=json.loads(json.dumps(job));job['producer_result']=str(d/'producer.json')
    write_json(d/'job.json',job);config=case_config(settings,case);write_json(d/'config.json',config)
    need(sha(ROOT/'pim_ooo-stream')==BIN_SHA,'stream binary changed')
    need(sha(settings['mmu'])==settings['mmu_sha256'],'MMU config changed')
    fd=executable_fd(ROOT/'pim_ooo-stream')
    sim=None;prod=None;sim_id=None;prod_id=None;start=time.monotonic();samples=0
    result=dict(status='failed',time=stamp(),model=settings['model'],unit=job['unit'],case=case,
                job=job,config_sha256=sha(d/'config.json'),binary_sha256=BIN_SHA,mmu_sha256=settings['mmu_sha256'],
                limits=dict(rss_plus_ram_workspace_gib=8,available_memory_gib=32,process_address_space_gib=12,
                            ram_workspace_mib=512,persistent_server_files=0,swap_bytes=0,seconds=seconds))
    producer_argv=['python3','-B',str(ROOT/'stream_native.py'),str(ROOT/(settings['model']+'-settings.json')),str(d/'job.json')]
    if cache:producer_argv+=['--cache-input',str(cache)]
    env=os.environ.copy();env.update(PIM_HOST_ASYNC_TRACE='0',PIM_HOST_TYPED_TRACE='0',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    try:
        guard(snapshot())
        with (d/'producer.log').open('wb') as plog,(d/'simulator.log').open('wb') as slog,(d/'resources.jsonl').open('w') as resources:
            prod=subprocess.Popen(producer_argv,stdout=subprocess.PIPE,stderr=plog,stdin=subprocess.DEVNULL,
                                  start_new_session=True,env=env)
            prod_id=identity(prod.pid)
            argv=['taskset','-c','6',f'/proc/self/fd/{fd}',str(d/'config.json'),settings['mmu'],'-',str(d/'output.json')]
            sim=subprocess.Popen(argv,stdin=prod.stdout,stdout=slog,stderr=slog,start_new_session=True,env=env,pass_fds=(fd,))
            prod.stdout.close()
            # taskset/exec may still be transitioning: capture the stable child command.
            for _ in range(100):
                sim_id=identity(sim.pid)
                if '/proc/self/fd/' in sim_id['command'] and 'taskset' not in sim_id['command']:break
                time.sleep(.01)
            for _ in range(100):
                prod_id=identity(prod.pid)
                if 'stream_native.py' in prod_id['command']:break
                time.sleep(.01)
            result['processes']=dict(simulator=sim_id,producer=prod_id)
            write_json(d/'launch.json',result['processes'])
            write_json(ROOT/'active.json',dict(label=label,started=stamp(),job=job,case=case,processes=result['processes']))
            while sim.poll() is None or prod.poll() is None:
                if sim.poll() not in (None,0):raise RuntimeError(f'simulator exited {sim.returncode}')
                if prod.poll() not in (None,0):raise RuntimeError(f'producer exited {prod.returncode}')
                s=snapshot();guard(s);write_json(ROOT/'resources-current.json',s)
                resources.write(json.dumps(s,separators=(',',':'))+'\n');resources.flush();samples+=1
                if time.monotonic()-start>seconds:raise TimeoutError('case wall limit')
                for path,cap in [(d/'simulator.log',8*1024**2),(d/'producer.log',2*1024**2),(d/'output.json',16*1024**2)]:
                    if path.exists() and path.stat().st_size>cap:raise RuntimeError('case file cap: '+str(path))
                time.sleep(5)
            need(sim.returncode==prod.returncode==0,'process return code')
        producer=json.loads((d/'producer.json').read_text());need(producer['status']=='passed','producer validation')
        output=json.loads((d/'output.json').read_text())
        metrics=validate(output,settings,job,case)
        if expected_gate:
            expected=json.loads(Path(expected_gate).read_text())
            need(output['summary']['measurement']==expected['measurement'],'full measured-statistic equivalence failed')
            need(output['summary']['cycles']==expected['whole_cycles'],'whole-cycle equivalence failed')
            need(metrics['layout_sha256']==expected['layout_sha256'],'gate physical layout mismatch')
        metrics['normalized_plain_sha256']=producer['normalized_plain_sha256']
        write_json(d/'metrics.json',metrics)
        result.update(status='validated',metrics=metrics,gate_equivalent=bool(expected_gate),
                      producer_sha256=sha(d/'producer.json'),output_sha256=sha(d/'output.json'))
    except BaseException as exc:
        result['error']=repr(exc)
        for p,ident in ((sim,sim_id),(prod,prod_id)):
            if p is not None and ident is not None:stop(p,ident)
    finally:
        os.close(fd)
        result.update(seconds=time.monotonic()-start,resource_samples=samples,
                      simulator_returncode=None if sim is None else sim.poll(),
                      producer_returncode=None if prod is None else prod.poll(),
                      all_children_reaped=(sim is None or sim.poll() is not None) and (prod is None or prod.poll() is not None))
        write_json(d/'result.json',result)
        write_json(ROOT/'active.json',dict(status=result['status'],last_label=label,time=stamp()))
    if result['status']!='validated':raise RuntimeError(result)
    return result
