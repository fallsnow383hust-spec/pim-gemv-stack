"""One bounded host-scheduler handoff; keep SSH login until independent archival."""
import json
import subprocess
import time
import traceback
from client import HERE, REPORT, ROOT, UNIT, SSH, remote, read, save, sha
from live_status import status


def main():
    current=status();assert current['service']['ActiveState']=='active'
    assert not current.get('controller_current'),'handoff already exists; inspect instead of restarting'
    simulations=[r for r in current['running'] if r['role']=='sim']
    assert len(simulations)==5 and not current['failures']
    state=current['state'];next_unit=UNIT+'-host-v2'
    spec=dict(controller=state['controller'],unit=UNIT,next_unit=next_unit,
              cgroup='/sys/fs/cgroup'+current['service']['ControlGroup'],expected_active_cases=len(simulations),
              campaign_started_utc=state['utc']-state['elapsed'],binary=read(REPORT/'build.json')['experiment'],
              utc=time.time(),successor_sha256=sha(HERE/'successor.py'))
    limits=dict(memory_limit_bytes=8*(1<<30),wall_seconds=72*3600,min_available=32*(1<<30),
                swap=0,ram_limit=512*(1<<20),explicit_user_approval=False,
                reason='Keep original memory cap; queue all 54 authorized cases without restarting the five running cases. Cumulative time starts at the first controller, not at handoff.')
    save(REPORT/'handover.json',spec);save(REPORT/'resource-policy.json',limits)
    hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 273600 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        assert hold.stdout.readline().strip()==b'READY'
        for name,data in [('successor.py',(HERE/'successor.py').read_bytes()),('handover.json',json.dumps(spec).encode()),
                          ('resource-policy.json',json.dumps(limits).encode())]:
            remote(f'test ! -e {ROOT}/{name} && cat > {ROOT}/{name}',input=data,timeout=40)
        seconds=max(1,int(limits['wall_seconds']-(time.time()-spec['campaign_started_utc'])))+60
        command=(f'systemd-run --user --quiet --wait --pipe --collect --unit={next_unit} -p WorkingDirectory={ROOT} '
                 f'-p MemoryMax=7400M -p MemorySwapMax=0 -p LimitAS=12884901888 -p LimitCORE=0 -p Nice=15 '
                 f'-p RuntimeMaxSec={seconds} -p AllowedCPUs=8-23 -p KillMode=control-group '
                 f'taskset -c 8-23 python3 -Bu {ROOT}/successor.py')
        with (REPORT/'handover-remote.log').open('xb') as log:
            proc=subprocess.Popen(SSH+[command],stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            save(REPORT/'handover-transport.json',dict(pid=proc.pid,hold_pid=hold.pid,unit=next_unit,utc=time.time()))
            code=proc.wait()
        save(REPORT/'handover-service-exit.json',dict(returncode=code,utc=time.time()))
        until=time.monotonic()+3600
        while not (REPORT/'FINAL_AUDIT.json').exists() and time.monotonic()<until:time.sleep(15)
        if not (REPORT/'FINAL_AUDIT.json').exists():raise TimeoutError('independent collector did not archive after service exit')
    except Exception:
        save(REPORT/f'handover-client-failure-{int(time.time())}.json',dict(utc=time.time(),error=traceback.format_exc()))
        raise
    finally:
        hold.stdin.close();hold.wait(timeout=30)


if __name__=='__main__':main()
