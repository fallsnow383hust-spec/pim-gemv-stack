"""SSH byte bridge only. Model file writes occur inside the persistent cgroup."""
import json
import os
from pathlib import Path
import resource
import sys
from gate_probe import proc

root=Path(__file__).resolve().parent
assert root.name=='qwen32b-capture-20261102-v1'
os.sched_setaffinity(0,{2});resource.setrlimit(resource.RLIMIT_AS,(128*1024**2,128*1024**2));resource.setrlimit(resource.RLIMIT_CORE,(0,0))
identity=proc(os.getpid());identity['affinity']=sorted(os.sched_getaffinity(0))
resuming=Path(__file__).name=='fifo_upload_bridge_resume1.py'
if resuming:
    import fcntl
    from model_resume1 import live_state
    lock=(root/'resume1-upload-bridge.lock').open('ab')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert live_state()['status']=='waiting_upload'
name=('resume1-' if resuming else '')+'upload-bridge-identity.json'
temporary=root/(name+'.tmp')
temporary.write_text(json.dumps(identity,indent=2)+'\n');temporary.replace(root/name)
written=0
fifo=root/('model-input-resume1.fifo' if resuming else 'model-input.fifo')
fd=os.open(fifo,os.O_WRONLY|os.O_NOFOLLOW|(os.O_NONBLOCK if resuming else 0))
os.set_blocking(fd,True)
with os.fdopen(fd,'wb',buffering=0) as out:
    while data:=sys.stdin.buffer.read(1024*1024):
        view=memoryview(data)
        while view:
            n=out.write(view);assert n>0;view=view[n:];written+=n
print(json.dumps(dict(bytes_forwarded=written)))
