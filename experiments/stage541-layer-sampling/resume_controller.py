"""Resume only the 48 never-started cases under the frozen Stage541 definition.

The original controller, simulator, converter, inputs, and old results stay intact.
Only this host-side scheduling wrapper and private no-swap service are new.
"""
import copy
import json
import os
from pathlib import Path
import resource
import sys
import time
import controller as original
import remote_common as common
import run_remote
from resume_contract import CASES, remaining_jobs, remaining_budget

ROOT=common.ROOT
RECOVERY=ROOT/'recovery-20261101'
BASE_GUARD=common.guard


def private_control():
    rel=next(x.split(':',2)[2] for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0:'))
    path=Path('/sys/fs/cgroup')/rel.lstrip('/')
    values={k:(path/k).read_text().strip() for k in ('memory.swap.max','memory.swap.current','memory.events')}
    if values['memory.swap.max']!='0' or values['memory.swap.current']!='0':
        raise RuntimeError('private resume service does not enforce zero swap')
    return dict(path=str(path),values=values)


def strict_guard(s):
    try:
        private_control()
        BASE_GUARD(s)
    except BaseException as exc:
        common.write_json(RECOVERY/'guard-failure.json',dict(time=common.stamp(),error=repr(exc),snapshot=s))
        raise


def verify_inputs(plan):
    for name,expected in plan['frozen_files'].items():
        if common.sha(ROOT/name)!=expected['sha256']:raise ValueError('frozen file changed: '+name)
    state=json.loads((ROOT/'state.json').read_text())
    if common.sha(ROOT/'state.json')!=plan['previous_state_sha256']:raise ValueError('state changed since inspection')
    settings={m:json.loads((ROOT/(m+'-settings.json')).read_text()) for m in ('smollm17','qwen7b')}
    pending=remaining_jobs(settings,state,[p.name for p in (ROOT/'runs').iterdir() if p.is_dir()])
    if pending!=plan['pending_labels'] or remaining_budget(state)!=plan['budget']:raise ValueError('resume plan mismatch')
    for item in state['completed']:
        d=ROOT/'runs'/item['label'];r=json.loads((d/'result.json').read_text())
        if common.sha(d/'result.json')!=item['result_sha256'] or r['status']!='validated' or not r['all_children_reaped']:
            raise ValueError('previous case is not immutable validated evidence: '+item['label'])
        for file,key in [('output.json','output_sha256'),('producer.json','producer_sha256'),('config.json','config_sha256')]:
            if common.sha(d/file)!=r[key]:raise ValueError('previous evidence changed: '+str(d/file))
    for s in settings.values():
        st=Path(s['source']).stat()
        got=dict(bytes=st.st_size,mtime_ns=st.st_mtime_ns,inode=st.st_ino,device=st.st_dev)
        if got!=s['source_identity']:raise ValueError('source stat changed')
        if common.sha(s['mmu'])!=s['mmu_sha256']:raise ValueError('MMU changed')
    for p in Path('/proc').iterdir():
        if not p.name.isdigit() or int(p.name)==os.getpid():continue
        try:
            cmd=(p/'cmdline').read_bytes().decode(errors='replace')
            if str(ROOT) in cmd and ('controller.py' in cmd or 'stream_native.py' in cmd or '/runs/' in cmd):
                raise RuntimeError('another Stage541 computation is live: '+str(p))
        except (FileNotFoundError,PermissionError):pass
    return state,settings,pending


def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_AS,(12*1024**3,12*1024**3))
    os.sched_setaffinity(0,{2,6})
    plan=json.loads((ROOT/'resume-plan-20261101.json').read_text())
    state,settings,pending=verify_inputs(plan)
    control=private_control();BASE_GUARD(common.snapshot())
    RECOVERY.mkdir(exist_ok=False)
    for name in ('state.json','active.json','resources-current.json','archive-request.json','archive-ack.json','controller.py.launch.json','events.jsonl','controller.py.log'):
        p=ROOT/name
        if p.exists():(RECOVERY/(name+'.before')).write_bytes(p.read_bytes())
    common.write_json(RECOVERY/'preflight.json',dict(time=common.stamp(),private_control=control,
        resources=common.snapshot(),plan=plan,old_results_verified=len(state['completed']),old_inputs_rehashed=False))
    ident=common.identity(os.getpid())
    common.write_json(ROOT/'resume-controller.launch.json',ident)
    common.write_json(ROOT/'controller-current.json',dict(launch_file='resume-controller.launch.json',
        original_launch_file='controller.py.launch.json',attempt='resume-20261101'))
    original.STATE=copy.deepcopy(state)
    original.STATE.pop('error',None);original.STATE.pop('finished',None)
    original.STATE.update(status='resuming_unrun_cases',current=None,resume_started=common.stamp(),
        resume=dict(plan='resume-plan-20261101.json',prior_failure='recovery-20261101/state.json.before',
                    initial_formal_completed=72,planned_remaining=48,budget=plan['budget']))
    original.STARTED=time.monotonic()-plan['budget']['prior_attempt_seconds']
    common.guard=strict_guard;original.guard=strict_guard;run_remote.guard=strict_guard
    original.save();original.event('RESUME_UNRUN_ONLY',remaining=48,budget=plan['budget'])
    try:
        # Only the newly generated RAM cache whose local SHA receipt is confirmed.
        request=json.loads((ROOT/'archive-request.json').read_text())
        ack=json.loads((ROOT/'archive-ack.json').read_text())
        if any(request[k]!=ack[k] for k in ('label','sha256','bytes')) or request['label']!='qwen7b-entry':
            raise ValueError('previous sample has no matching local archive acknowledgement')
        cache=ROOT/request['relative_path']
        if cache.exists():original.wait_archived(cache,request)
        s=settings['qwen7b']
        for unit in s['plan']['units'][1:]:
            cache,request=original.prepare_cache(s,unit)
            for warm in (1,4):
                for case in CASES:
                    label=f'qwen7b-{unit["name"]}-w{warm}-{case}'
                    if label!=pending[0]:raise ValueError('unexpected continuation order')
                    original.execute(s,original.make_job(s,unit,warm),case,label,cache if warm==1 else None)
                    pending.pop(0)
            original.wait_archived(cache,request)
        if pending:raise ValueError('unfinished schedule')
        original.STATE.update(status='all_cases_validated_pending_local_aggregate',current=None,finished=common.stamp())
        original.save();original.event('ALL_CASES_VALIDATED',formal_cases=120)
    except BaseException as exc:
        original.STATE.update(status='failed',error=repr(exc),finished=common.stamp())
        original.save();original.event('RESUME_FAILED',error=repr(exc),unrun=pending)
        common.write_json(RECOVERY/'failure.json',dict(time=common.stamp(),error=repr(exc),
            snapshot=common.snapshot(),remaining=pending))
        raise
    finally:
        common.write_json(RECOVERY/'attempt-end.json',dict(time=common.stamp(),status=original.STATE['status'],
            formal_completed=sum(not x['gate'] for x in original.STATE['completed']),private_control=private_control()))


if __name__=='__main__':main()
