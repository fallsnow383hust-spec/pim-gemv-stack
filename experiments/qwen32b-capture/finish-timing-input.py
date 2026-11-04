"""Finish a single foreground experiment after its Windows receiver exits."""
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from timing_profile import LABEL, RUN_NAME, WINDOWS_RUN, SERVER_RAM_RUN, SERVICE_STREAM_RUN, audit
from timing_input import FIRST

RUN = {(): RUN_NAME, ("--windows-archive",): WINDOWS_RUN, ("--server-ram",): SERVER_RAM_RUN, ("--service-stream",):SERVICE_STREAM_RUN}[tuple(sys.argv[1:])]
ROOT = FIRST.parent / RUN
SSH = ["ssh","-T","-o","BatchMode=yes","-o","ConnectTimeout=12","-i",
       "C:/Users/feiya/.ssh/id_ed25519_codex_pim_server","pim-server","python3 -B -"]

# This code is sent on stdin, so its arguments never appear as job identities.
REMOTE = """
import base64,hashlib,json,os,signal,subprocess,time
from pathlib import Path
assert run in ('qwen32b-timing-input-v1','qwen32b-timing-input-v2','qwen32b-timing-input-v3','qwen32b-timing-input-v4')
r=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')/run
u='pim-'+run+'.service'
def read(p):return json.loads((r/p).read_bytes())
def unit():
    out=subprocess.check_output(['systemctl','show',u,'-p','ActiveState,MainPID,InvocationID,ControlGroup'],text=True)
    return dict(line.split('=',1) for line in out.splitlines())
assert read('capture-request.json')['invocation_id']==wanted
before=unit()
stopped=False
if failed and before['ActiveState']=='active':
    ident=read('controller-identity.json')['identity']
    pid=int(before['MainPID'])
    assert pid==ident['pid'] and before['InvocationID']==wanted
    fd=os.pidfd_open(pid)
    try:
        p=Path('/proc')/str(pid)
        st=(p/'stat').read_text().split(') ',1)[1].split()
        cmd=(p/'cmdline').read_bytes()
        assert tuple(map(int,(st[19],st[2],st[3])))==(ident['start_ticks'],ident['pgid'],ident['sid'])
        assert cmd.replace(bytes([0]),b' ').decode()==ident['command']
        assert cmd.split(bytes([0]))[:-1]==[b'/usr/bin/python3',b'-B',os.fsencode(r/'reference_round2.py'),b'--service']
        assert p.stat().st_uid==1001 and os.sched_getaffinity(pid)=={2}
        assert (p/'cgroup').read_text().strip()=='0::/system.slice/'+u
        signal.pidfd_send_signal(fd,signal.SIGTERM)
        stopped=True
    finally:os.close(fd)
end=time.monotonic()+90
while time.monotonic()<end and unit()['ActiveState'] in ('activating','active','deactivating'):
    time.sleep(1)
after=unit()
processes=[]
for p in Path('/proc').glob('[0-9]*/cmdline'):
    try: c=p.read_bytes().replace(bytes([0]),b' ').decode(errors='replace')
    except OSError:continue
    if str(r) in c:processes.append([p.parent.name,c])
files={}
names=['controller-identity.json','capture-exit.json','model-stage-resource-current.json','model-stage-guard-failure.json',
       'model-stage-resources.jsonl','qwen32b-capture/launch.json','qwen32b-capture/process-result.json',
       'qwen32b-capture/failure.json','qwen32b-first-v1/markers.jsonl','qwen32b-first-v1/inventory.json',
       'qwen32b-first-v1/workload.json','qwen32b-first-v1/routing.json']
names += [p.name for p in r.glob('failure-*.json')]
names += [p.name for p in r.glob('swap-trigger-*.json')]
if run in ('qwen32b-timing-input-v3','qwen32b-timing-input-v4'):
    names.append('host-memory-stop.json')
if run=='qwen32b-timing-input-v4':
    names += ['transport-listener.json','transport-connected.json','transport-result.json']
total=0
for n in names:
    p=r/n
    if not p.exists():continue
    assert not p.is_symlink() and p.is_file() and p.stat().st_size<64<<20
    total+=p.stat().st_size
    assert total<96<<20
    data=p.read_bytes()
    files[n]=[hashlib.sha256(data).hexdigest(),base64.b64encode(data).decode()]
print(json.dumps(dict(before=before,stopped_controller=stopped,after=after,processes=processes,
                      at=time.time(),files=files)))
"""


def save_new(path,data):
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        if path.read_bytes()!=data:
            raise ValueError(f"conflicting evidence at {path}")
    else:
        with path.open("xb") as out:
            out.write(data)


def save_json(name,value):
    save_new(ROOT/name,(json.dumps(value,indent=2)+"\n").encode())


def main():
    if not __debug__:
        raise RuntimeError("evidence checks require assertions")
    receipt=json.loads((ROOT/(LABEL+"-transport.json")).read_bytes())
    request=json.loads((ROOT/"capture-request-receipt.json").read_bytes())
    assert request["request"]["run_name"] == RUN
    assert receipt["status"] in ("failed","complete")
    failed=receipt["status"]=="failed"
    wanted=request["request"]["invocation_id"]
    cmd=f"wanted={wanted!r}\nfailed={failed!r}\nrun={RUN!r}\n"+REMOTE
    result=json.loads(subprocess.check_output(SSH,input=cmd.encode(),timeout=130))
    digests={}
    for name,(digest,encoded) in result.pop("files").items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT.resolve())
        data=base64.b64decode(encoded,validate=True)
        assert hashlib.sha256(data).hexdigest()==digest
        save_new(path,data)
        digests[name]=digest
    save_json("server-finish.json",result)
    save_json("capture-evidence-sha.json",dict(run=RUN,sha256=digests))
    if result["processes"] or result["after"]["ActiveState"] not in ("inactive","failed"):
        raise RuntimeError("inspect outstanding task processes before closing")
    if failed:
        raise RuntimeError("transport failed; partial input and server evidence preserved")
    if ("capture-exit.json" not in digests or "host-memory-stop.json" in digests
            or any(name.startswith('swap-trigger-') for name in digests)
            or any("failure" in name for name in digests)):
        raise RuntimeError("server did not record a clean capture exit; evidence preserved")
    if RUN==SERVICE_STREAM_RUN:
        state=json.loads((ROOT/"transport-result.json").read_bytes())
        if state["status"]!="complete":raise RuntimeError("service stream failed; evidence preserved")
    audit(RUN)
    print("Independent timing-input audit complete.")


if __name__=="__main__":
    main()
