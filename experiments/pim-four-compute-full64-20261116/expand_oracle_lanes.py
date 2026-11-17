"""Expand the two running Oracle lanes at their next admission boundaries, preserving in-flight attempts."""
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from datetime import datetime

SHARED=Path('/tmp/pim-four-oracle-shared-20261117')
BASE=Path('/tmp/pim-four-compute-strata-20261116-v1')
CORES={'a':4,'b':8,'c':16,'d':20}


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def save(path,data):
    tmp=path.with_suffix('.writing')
    tmp.write_text(json.dumps(data,indent=2)+'\n')
    tmp.replace(path)


def unit(directory):
    cmd=['systemctl','--user','show',directory.name+'.service']
    for name in ('LoadState','ActiveState','InvocationID','ControlGroup','MemoryMax','MemorySwapMax','CPUQuotaPerSecUSec'):
        cmd.extend(['-p',name])
    out=subprocess.run(cmd,text=True,capture_output=True,timeout=10)
    return dict(line.split('=',1) for line in out.stdout.splitlines() if '=' in line)


def processes(properties):
    group=properties.get('ControlGroup','')
    if not group:
        return []
    procs=Path('/sys/fs/cgroup')/group.lstrip('/')/'cgroup.procs'
    if not procs.is_file():
        return []
    names=[]
    for pid in procs.read_text().split():
        try:
            names.append((Path('/proc')/pid/'comm').read_text().strip())
        except (FileNotFoundError,ProcessLookupError):
            pass
    return names


def launch(directory,lane):
    return subprocess.run(['systemd-run','--user','--unit='+directory.name+'.service','-p','CPUQuota=100%',
        '-p','MemoryMax=21474836480','-p','MemorySwapMax=0','-p','LimitCORE=0','-p','UMask=0077','-p','Nice=10',
        '-p','WorkingDirectory='+str(directory),'/usr/bin/taskset','-c',str(CORES[lane]),'/usr/bin/python3',
        '-B',str(directory/'oracle_worker.py'),lane],check=True,capture_output=True,text=True,timeout=20)


def main(digest,old):
    paths={k:SHARED.parent/('pim-four-oracle-'+k+'-20261117') for k in CORES}
    releases=SHARED/'four-lane'
    source=releases/'oracle_worker.py'
    assert hashlib.sha256(source.read_bytes()).hexdigest()==digest
    assert len({(Path('/sys/devices/system/cpu')/f'cpu{x}'/'topology/core_id').read_text().strip()
                for x in [6,*CORES.values()]})==5
    # Hold the old admission lock only. An active simulator keeps its CPU and finishes normally.
    with (SHARED/'admission.lock').open('rb') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        receipt=dict(start=now(),new_source_sha256=digest,prior=old,cores=CORES,added={},switched={})
        for k in old:
            p=paths[k]
            assert unit(p)['InvocationID']==old[k]
            data=json.loads((p/'oracle.json').read_bytes())
            in_scope={(w+'-warm1/'+v) for w in ('layer-001','layer-011','layer-032','layer-053','layer-064','entry','head_tail')
                      for v in (('pim-l1',) if k=='a' else ('mshr-release',))}
            in_scope.add('layer-001-warm1/'+('mshr-only' if k=='a' else 'leaf-release'))
            assert set(data['accepted'])<=in_scope and (data['current'] in in_scope)
        assert all(not paths[k].exists() for k in ('c','d'))
        (SHARED/'admission-v2.lock').touch(mode=0o600,exist_ok=False)
        for k,p in paths.items():
            if k in ('c','d'):
                p.mkdir(mode=0o700)
                for f in ('strata_campaign.py','strata_feed.py'):shutil.copy2(SHARED/f,p/f)
                shutil.copy2(BASE/'ram_workspace.py',p/'ram_workspace.py')
            tmp=p/'oracle_worker.upgrade'
            shutil.copy2(source,tmp)
            tmp.replace(p/'oracle_worker.py')
        for k in ('c','d'):
            launch(paths[k],k)
            receipt['added'][k]=dict(time=now(),unit=unit(paths[k]))
        save(releases/'handoff.json',receipt)
        pending=set(old)
        while pending:
            for k in tuple(pending):
                p=paths[k];prop=unit(p)
                if prop['InvocationID']==old[k] and prop['ActiveState']=='active':
                    act=json.loads((p/'activity.json').read_bytes())
                    # A waiting legacy controller is blocked in flock; no new child can start under the old order.
                    if act.get('status')!='waiting' or 'pim_ooo' in processes(prop):
                        continue
                if prop['InvocationID']==old[k]:
                    previous=json.loads((p/'oracle.json').read_bytes())
                    if not (releases/(k+'-before.json')).is_file():
                        save(releases/(k+'-before.json'),previous)
                    if prop['LoadState']=='loaded':
                        subprocess.run(['systemctl','--user','restart',p.name+'.service'],check=True,timeout=25)
                    else:
                        launch(p,k)
                    prop=unit(p)
                assert prop['ActiveState']=='active' and prop['InvocationID']!=old[k]
                current=json.loads((p/'oracle.json').read_bytes())
                if len(current['order'])!=8:
                    continue
                receipt['switched'][k]=dict(time=now(),unit=prop,accepted=list(current['accepted']))
                save(releases/'handoff.json',receipt)
                pending.remove(k)
            if pending:
                time.sleep(2)
        receipt['end']=now()
        save(releases/'handoff.json',receipt)


if __name__=='__main__':
    main(sys.argv[1],dict(a=sys.argv[2],b=sys.argv[3]))
