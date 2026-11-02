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
temporary=root/'upload-bridge-identity.json.tmp'
temporary.write_text(json.dumps(identity,indent=2)+'\n');temporary.replace(root/'upload-bridge-identity.json')
written=0
with (root/'model-input.fifo').open('wb',buffering=0) as out:
    while data:=sys.stdin.buffer.read(1024*1024):
        view=memoryview(data)
        while view:
            n=out.write(view);assert n>0;view=view[n:];written+=n
print(json.dumps(dict(bytes_forwarded=written)))
