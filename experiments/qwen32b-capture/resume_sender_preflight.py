"""Read-only receiver inspection and Windows admission for the November 3 upload."""
import json
import sys
import time
from local_common import REPORT, ROOT, GIB, guard, resource_snapshot, save, single_cpu
from upload_model import BASE, remote_access

REMOTE = r'''
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, BASE_PATH)
from model_resume1 import BASE, FILE, SIZE, UNIT, read, live_state
from gate_probe import proc
state=live_state()
identity=read(BASE,'resume1-model-controller-identity.json')
actual=proc(identity['identity']['pid'])
siblings=[]
for p in Path('/proc').glob('[0-9]*'):
    try:
        args=(p/'cmdline').read_bytes().split(bytes([0]))
        if any(str(BASE).encode()+b'/' in a for a in args):
            info=proc(int(p.name))
            if info:siblings.append(info)
    except (FileNotFoundError,PermissionError,ProcessLookupError):pass
part=BASE/(FILE+'.partial')
v=os.statvfs(BASE)
avail=int(next(s.split()[1] for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:')))*1024
cg=Path(identity['cgroup'])
def small(n):
    return read(BASE,n) if (BASE/n).is_file() else None
print(json.dumps(dict(at=time.time(),state=state,stage=small('resume1-model-stage-state.json'),
    failures=[p.name for p in BASE.glob('resume1-*failure*.json')],
    actual=actual,related=siblings,prefix=small('resume1-prefix-verified.json'),
    retained=part.stat().st_size if part.exists() else None,inode=part.stat().st_ino if part.exists() else None,
    mem_available=avail,disk_free=v.f_bavail*v.f_frsize,affinity=sorted(os.sched_getaffinity(actual['pid'])) if actual else None,
    cgroup={n:int((cg/n).read_text()) for n in ('memory.current','memory.high','memory.max','memory.swap.max','memory.swap.current') if (cg/n).exists()})))
'''

def inspect():
    return remote_access.call('BASE_PATH='+repr(BASE)+'\n'+REMOTE)

def admit(tag):
    single_cpu()
    assert tag.isalnum()
    policy=json.loads((REPORT/'resume1-windows-upload-authorization-20261103.json').read_text(encoding='utf8'))
    previous=json.loads((REPORT/'resume1-receiver-ready-20261103-0852.json').read_text(encoding='utf8'))['server']
    samples=[]
    for i in range(3):
        if i:time.sleep(10)
        samples.append(resource_snapshot())
    server=inspect()
    name='resume1-preflight-'+tag+'.json'
    assert not (REPORT/name).exists()
    receipt=dict(samples=samples,server=server,policy=policy,passed=False)
    try:
        assert min(x['available'] for x in samples)>=6.5*GIB, 'Windows restart floor 6.5 GiB'
        guard(min_available_gib=6.5)
        s=server['state'];p=server['prefix'];pid=server['actual']['pid']
        assert s['status']=='waiting_upload' and not server['failures'],s
        assert all(server['actual'][k]==previous['actual'][k] for k in ('pid','command','start_ticks','sid','pgid'))
        assert s['controller_ticks']==server['actual']['start_ticks'] and server['affinity']==[2]
        assert p==previous['prefix'] and server['inode']==p['inode'] and server['retained']==s['bytes_received']
        assert s['bytes_received']>=p['bytes'] and len(s['prefix_sha256'])==64
        assert [x['pid'] for x in server['related']]==[pid], server['related']
        assert server['mem_available']>=32*GIB and server['actual']['VmSwap']==0
        assert server['disk_free']-(s['total_bytes']-s['bytes_received'])-(64<<20)>=32*GIB
        receipt['passed']=True
    finally:save(name,receipt)
    print(json.dumps(dict(receipt=name,passed=True,available_gib=[round(x['available']/GIB,2) for x in samples],offset=s['bytes_received'])))

if __name__=='__main__':
    if sys.argv[1:]==['--status']:print(json.dumps(inspect()))
    else:admit(sys.argv[1])
