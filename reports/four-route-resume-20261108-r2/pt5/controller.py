"""Fixed 168-case queue, waiting for the unrelated 32B service to finish."""
import os
import resource
import subprocess
import time
from pathlib import Path
from runtime import ROOT,GIB,read,save,sha,snapshot,guard,identity,run

UNIT='pim-pt5-resume-20261108-r2.service'
OLD_UNIT='pim-qwen32b-oracle-20261107.service'
OLD_ROOT='/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-oracle-20261107-v1'


def verify_runtime():
    manifest=read(ROOT/'runtime-manifest.json')
    for name,digest in manifest['files'].items():assert sha(ROOT/name)==digest,name
    return manifest


def old_queue_quiet():
    p=subprocess.run(['systemctl','show',OLD_UNIT,'--property=ActiveState,SubState,MainPID,ControlGroup'],capture_output=True,text=True)
    info=dict(s.split('=',1) for s in p.stdout.splitlines() if '=' in s)
    if info.get('ActiveState') not in ('inactive','failed'):return False,info
    if info.get('MainPID','0')!='0':return False,info
    cg=Path('/sys/fs/cgroup')/info.get('ControlGroup','').lstrip('/')
    if info.get('ControlGroup') and (cg/'cgroup.procs').exists() and (cg/'cgroup.procs').read_text().strip():return False,info
    for q in Path('/proc').iterdir():
        if not q.name.isdigit():continue
        try:
            if OLD_ROOT.encode() in (q/'cmdline').read_bytes():return False,info
        except (FileNotFoundError,PermissionError,ProcessLookupError):pass
    return True,info


def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_AS,(12*GIB,12*GIB))
    os.sched_setaffinity(0,{9})
    with (ROOT/'controller.once').open('x') as f:f.write(str(time.time()))
    started=time.time();deadline=1794291038.9971867
    assert started<deadline, "original five-level deadline expired"
    window=dict(started=started,deadline=deadline,identity=identity(os.getpid()),unit=UNIT,invocation_id=os.environ['INVOCATION_ID'])
    save(ROOT/'activation-window.json',window)
    binary=ROOT/'build-5-link-fix/pim_ooo';binary_sha=sha(binary)
    assert binary_sha==verify_runtime()['binary_sha256']
    completed=list(read(ROOT/'carried.json')['labels'])
    save(ROOT/'state.json',dict(status='waiting_for_32b_exit',completed=completed,planned=168,deadline=deadline))
    while True:
        guard(snapshot())
        if time.time()>deadline:raise TimeoutError('72h deadline while waiting')
        ready,info=old_queue_quiet()
        save(ROOT/'prerequisite.json',dict(time=time.time(),ready=ready,unit=info))
        if ready:break
        time.sleep(30)
    rows=[]
    for _ in range(3):
        s=snapshot();guard(s);rows.append(s);time.sleep(10)
    save(ROOT/'admission.json',rows)
    assert all(s['available']>=50*GIB for s in rows),'insufficient starting headroom'
    assert old_queue_quiet()[0],'32B became active before formal dispatch'
    assert read(ROOT/'build-complete.json')['status']=='built_layout_and_four_level_regression_passed_trace_equivalence_passed'
    for item in read(ROOT/'jobs.json'):
        if time.time()>deadline:raise TimeoutError('batch absolute deadline')
        verify_runtime()
        save(ROOT/'state.json',dict(status='running',current=item['label'],completed=completed,planned=168,deadline=deadline))
        run(item,deadline,binary_sha)
        folder=ROOT/'runs'/item['label'];result_sha=sha(folder/'result.json')
        save(ROOT/'state.json',dict(status='waiting_local_acceptance',current=item['label'],result_sha256=result_sha,completed=completed,planned=168,deadline=deadline))
        wait_start=time.time()
        while True:
            guard(snapshot())
            ack=ROOT/'acks'/(item['label']+'.json')
            if ack.exists():
                assert read(ack)['result_sha256']==result_sha
                break
            if time.time()>min(deadline,wait_start+1800):raise TimeoutError('local audit acknowledgement absent')
            time.sleep(10)
        completed.append(item['label'])
    save(ROOT/'state.json',dict(status='complete',completed=completed,planned=168,finished=time.time(),deadline=deadline))


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        save(ROOT/'failure.json',dict(time=time.time(),error=repr(exc)))
        raise
