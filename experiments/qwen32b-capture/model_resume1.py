"""One authorized in-place recovery for the November 2 model only."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import time
from datetime import datetime

from model_transfer_protocol import receive_part

UNIT = 'pim-qwen32b-resume1-20261102.service'
BASE = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1')
FILE = 'Qwen2.5-32B-Instruct-bf16.gguf'
SIZE, PREFIX = 65535969216, 43471839232
PREFIX_SHA = '440ba3a784657246eeb60a69fa392533c6740ad04f51af81a09b3bb8be31f3c3'
FULL_SHA = '15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132'
REVISION = '5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd'
GIB = 1 << 30
MARGIN = 64 << 20
END = '2026-11-03T02:14:30.601063+00:00'


def read(root, name):
    return json.loads((root/name).read_text())


def disk_budget(root, used):
    part = root/(FILE+'.partial')
    have = part.lstat().st_size if part.exists() else (root/FILE).stat().st_size
    assert PREFIX <= have <= SIZE
    v = os.statvfs(root)
    free = v.f_bavail*v.f_frsize
    remaining = SIZE-have
    assert free-remaining-MARGIN >= 32*GIB, 'projected free space below reserve'
    assert used+remaining+MARGIN < 64*GIB, 'projected task storage exceeds cap'
    return dict(disk_free=free, remaining=remaining, projected_free=free-remaining,
                small_file_margin=MARGIN, task_bytes=used)


def preflight(root):
    assert os.getuid()==os.geteuid()==1001 and root==root.resolve()==BASE
    assert not any(os.path.lexists(root/n) for n in
                   (FILE,'qwen32b-reference','qwen32b-capture','qwen32b-first-v1',
                    'capture-request.json','resume1-model-controller.once','model-input-resume1.fifo',
                    'resume1-model-controller-failure.json','resume1-model-stage-guard-failure.json'))
    p=(root/(FILE+'.partial')).lstat()
    assert stat.S_ISREG(p.st_mode) and p.st_uid==1001 and p.st_nlink==1 and p.st_size==PREFIX
    auth=read(root,'AUTHORIZATION.json');extra=read(root,'resume1-authorization.json')
    assert auth['deadline_utc']==extra['deadline_utc']==END and time.time()<datetime.fromisoformat(END).timestamp()
    assert extra['user_reply']=='同意续传' and extra['permitted_new_receivers']==1
    assert read(root,'model-transfer-plan.json')==dict(bytes=SIZE,sha256=FULL_SHA,revision=REVISION)
    old=read(root,'model-receive-state.json'); assert old['status']=='waiting_upload'
    assert (old['bytes_received'],old['total_bytes'],old['prefix_sha256'])==(PREFIX,SIZE,PREFIX_SHA)
    prior=read(root,'model-controller-identity.json')
    assert int((root/'model-controller.once').read_text())==prior['identity']['pid']==2933112
    assert prior['identity']['start_ticks']==183183048 and not Path(prior['cgroup']).exists()
    assert read(root,'model-service-launch.json')['preflight']['free_bytes']>=96*GIB
    avail=int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024
    assert avail>=32*GIB
    used=sum(x.stat().st_size for x in root.rglob('*') if x.is_file())
    return dict(mem_available=avail,device=p.st_dev,inode=p.st_ino,**disk_budget(root,used))


def verify_prefix(file, size, expected, check):
    digest=hashlib.sha256()
    left=size
    while left:
        data=file.read(min(8<<20,left))
        if not data:raise ValueError('short retained prefix')
        digest.update(data);left-=len(data)
        check()
    if digest.hexdigest()!=expected:raise ValueError('retained prefix SHA256 mismatch; no append')
    return digest


def live_state():
    """Never accept a stale state or an old user manager's FIFO."""
    from gate_probe import proc
    for name in ('resume1-model-controller-failure.json','resume1-model-stage-guard-failure.json'):
        if (BASE/name).exists():return dict(status='failed',file=name)
    once=BASE/'resume1-model-controller.once'
    unit=subprocess.run(['systemctl','show',UNIT,'-p','MainPID','-p','ActiveState','-p','ControlGroup'],
                        text=True,capture_output=True,timeout=8)
    fields=dict(x.split('=',1) for x in unit.stdout.splitlines() if '=' in x)
    p=int(fields.get('MainPID') or 0)
    if not p or fields.get('ActiveState')!='active':
        return dict(status='receiver_exited' if once.exists() else 'awaiting_system_service')
    identity_path=BASE/'resume1-model-controller-identity.json'
    if not identity_path.exists():return dict(status='checking_retained_prefix')
    identity=read(BASE,identity_path.name);actual=proc(p);expect=identity['identity']
    assert actual and all(actual[k]==expect[k] for k in ('pid','sid','pgid','start_ticks','command'))
    assert actual['command']=='/usr/bin/python3 -B '+str(BASE/'model_controller_resume1.py')+' '
    cg='/system.slice/'+UNIT
    assert fields['ControlGroup']==cg and Path('/proc',str(p),'cgroup').read_text().strip()=='0::'+cg
    assert identity['cgroup']=='/sys/fs/cgroup'+cg and os.sched_getaffinity(p)=={2}
    assert Path('/proc',str(p)).stat().st_uid==1001
    c=Path(identity['cgroup'])
    assert [int((c/n).read_text()) for n in ('memory.high','memory.max','memory.swap.max','memory.swap.current')]==[6*GIB,7*GIB,0,0]
    state=BASE/'resume1-model-receive-state.json'
    if not state.exists():return dict(status='checking_retained_prefix')
    s=read(BASE,state.name)
    if s['status']=='waiting_upload':
        proof=read(BASE,'resume1-prefix-verified.json')
        assert proof['bytes']==PREFIX and proof['sha256']==PREFIX_SHA and int(once.read_text())==p
        f=(BASE/(FILE+'.partial')).lstat()
        assert s['controller_ticks']==actual['start_ticks'] and f.st_ino==proof['inode'] and s['bytes_received']==f.st_size
        assert s['total_bytes']==SIZE and stat.S_ISFIFO((BASE/'model-input-resume1.fifo').lstat().st_mode)
    return s


def receive_existing(root, save, snapshot, phase):
    part=root/(FILE+'.partial'); final=root/FILE; fifo=root/'model-input-resume1.fifo'
    fd=os.open(part,os.O_RDWR|os.O_APPEND|os.O_NOFOLLOW)
    with os.fdopen(fd,'r+b',buffering=0) as dest:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        st=os.fstat(fd);assert st.st_size==PREFIX and st.st_nlink==1 and stat.S_ISREG(st.st_mode)
        phase('checking_retained_prefix')
        dest.seek(0); snapshot(True)
        last=0.0
        def check():
            nonlocal last
            if time.monotonic()-last>=2:
                snapshot();last=time.monotonic()
        digest=verify_prefix(dest,PREFIX,PREFIX_SHA,check)
        def same_file(size):
            other=part.lstat()
            assert (other.st_dev,other.st_ino,other.st_nlink,other.st_size)==(st.st_dev,st.st_ino,1,size)
        same_file(PREFIX);snapshot(True)
        save('prefix-verified.json',dict(bytes=PREFIX,sha256=digest.hexdigest(),inode=st.st_ino,at=time.time()))
        os.mkfifo(fifo,0o600);offset=PREFIX;last_update=0.0
        identity=read(root,'resume1-model-controller-identity.json')['identity']
        def publish(status,n):
            save('model-receive-state.json',dict(status=status,bytes_received=n,total_bytes=SIZE,
                 prefix_sha256=digest.hexdigest(),controller_ticks=identity['start_ticks'],at=time.time()))
        def progress(n):
            nonlocal last_update
            phase('receiving_model')
            if time.monotonic()-last_update>=5:
                publish('receiving_model',n);last_update=time.monotonic()
        while offset<SIZE:
            same_file(offset);snapshot(True);phase('waiting_upload');publish('waiting_upload',offset)
            with fifo.open('rb',buffering=0) as source:
                offset=receive_part(source,dest,offset,SIZE,digest,progress)
            os.fsync(fd)
        same_file(SIZE);assert digest.hexdigest()==FULL_SHA and not os.path.lexists(final)
        part.rename(final)
    save('model-receive-state.json',dict(status='verified',bytes_received=SIZE,total_bytes=SIZE,
                                         sha256=digest.hexdigest(),path=str(final),at=time.time()))
    return final
