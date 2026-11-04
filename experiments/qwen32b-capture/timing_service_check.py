"""Run on pim-server via stdin. Verify the fresh unit and optionally submit its single request."""
import hashlib
import json
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys
import time

SERVICE_STREAM = sys.argv[-1:] == ["--service-stream"]
SERVER_RAM = SERVICE_STREAM or sys.argv[-1:] == ["--server-ram"]
RUN_NAME = {"--service-stream":"qwen32b-timing-input-v4","--server-ram": "qwen32b-timing-input-v3", "--windows-archive": "qwen32b-timing-input-v2"}.get(sys.argv[-1], "qwen32b-timing-input-v1")
RUN = Path("/home/xfy/projects/pim-gemv-stack-stage512-20260927") / RUN_NAME
UNIT = "pim-" + RUN_NAME + ".service"
DEST = RUN / "qwen32b-first-v1"
MODEL_SHA = "15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132"


def read(path):
    return json.loads(path.read_bytes())


def live(identity, argv):
    from gate_probe import proc
    pid = identity["pid"]
    actual = proc(pid)
    assert actual and all(actual[k] == identity[k] for k in ("command", "start_ticks", "pgid", "sid", "pid"))
    assert Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[:-1] == [os.fsencode(s) for s in argv]
    assert os.sched_getaffinity(pid) == {2} and actual["VmSwap"] == 0
    return actual


def main():
    assert __debug__
    sys.path.insert(0, str(RUN))
    from datetime import datetime
    from timing_profile import deadline_for
    deadline=datetime.fromisoformat(deadline_for(RUN_NAME)).timestamp()
    mode = sys.argv[1]
    fields = "LoadState,ActiveState,SubState,MainPID,InvocationID,ControlGroup"
    out = subprocess.check_output(["systemctl","show",UNIT,"-p",fields],text=True)
    unit = dict(line.split("=",1) for line in out.splitlines())
    failures = sorted(p.name for p in RUN.glob("failure-*.json"))
    failures += [n for n in ("model-stage-guard-failure.json", "qwen32b-capture/failure.json") if (RUN/n).exists()]
    report = {"unit":unit, "at":time.time(), "once":(RUN/"capture.once").exists(),
              "controller_recorded":(RUN/"controller-identity.json").is_file(),
              "expired":time.time() >= deadline, "failures":failures,
              "listener_ready":(RUN/"transport-listener.json").exists(),
              "requested":(RUN/"capture-request.json").exists()}
    if mode == "state":
        print(json.dumps(report))
        return
    assert not report["expired"], "capture deadline expired"
    assert mode in ("ready","request") and not report["requested"] and not report["failures"]
    assert report["once"] and unit["ActiveState"]=="active" and unit["SubState"]=="running"
    cgpath="/system.slice/"+UNIT
    assert unit["ControlGroup"]==cgpath and len(unit["InvocationID"])==32
    pid=int(unit["MainPID"])
    assert int((RUN/"capture.once").read_text())==pid
    controller=live(read(RUN/"controller-identity.json")["identity"],
                    ["/usr/bin/python3","-B",str(RUN/"reference_round2.py"),"--service"])
    assert controller["pid"]==pid and resource.prlimit(pid,resource.RLIMIT_AS)==(128<<30,128<<30)
    assert Path(f"/proc/{pid}/cgroup").read_text().strip()=="0::"+cgpath
    assert Path(f"/proc/{pid}").stat().st_uid==1001
    cg=Path("/sys/fs/cgroup"+cgpath)
    limits={k:(cg/k).read_text().strip() for k in ("memory.high","memory.max","memory.swap.max","memory.swap.current")}
    assert list(limits.values())==(["max","max","0","0"] if SERVER_RAM else [str(6<<30),str(7<<30),"0","0"])
    if SERVER_RAM:
        for parent in cg.parents:
            if parent==Path("/sys/fs/cgroup").parent:
                break
            for name in ("memory.high","memory.max"):
                path=parent/name
                if path.exists():
                    assert path.read_text().strip()=="max", "a parent cgroup caps capture RAM: "+str(path)
    ev=dict(line.split() for line in (cg/"memory.events").read_text().splitlines())
    assert ev["oom"]==ev["oom_kill"]=="0"
    available=next(int(line.split()[1])*1024 for line in Path("/proc/meminfo").read_text().splitlines()
                   if line.startswith("MemAvailable:"))
    assert available>=32<<30 and stat.S_ISFIFO((DEST/"selected.fifo").lstat().st_mode)
    assert not (RUN/"qwen32b-capture").exists()
    assert {int(x) for x in (cg/"cgroup.procs").read_text().split()}=={pid}
    report.update(controller=controller, limits=limits, mem_available=available)
    auth=read(RUN/"AUTHORIZATION.json")
    assert auth["max_capture_attempts"]==1 and auth["server_gguf_sha256"]==MODEL_SHA
    assert auth["run_name"] == RUN.name and auth["system_unit"] == UNIT
    if SERVER_RAM:
        assert auth["server_task_ram_policy"]=="observe_only" and auth["host_available_min_gib"]==32
    if SERVICE_STREAM:
        listener=read(RUN/"transport-listener.json")
        assert listener["address"]=="127.0.0.1" and 1024<=listener["port"]<=65535
        assert listener["controller_pid"]==pid and listener["invocation_id"]==unit["InvocationID"]
        assert listener["deadline"]==deadline and listener["token_sha256"]==auth["transport_token_sha256"]
        assert listener["transport"]==auth["transport_mode"]=="service-loopback-v1"
        assert not (DEST/"bridge-identity.json").exists()
        report["listener"]=listener
    bargv=["python3","-B",str(RUN/"stream_bridge.py"),str(DEST),"selected"]
    matches=[]
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            argv=p.read_bytes().split(b"\0")[:-1]
        except OSError:
            continue
        if os.fsencode(str(RUN/"stream_bridge.py")) in argv:
            matches.append(int(p.parent.name))
    if mode == "ready":
        assert not matches and not (DEST/"bridge-identity.json").exists()
        if SERVICE_STREAM:assert not (RUN/"transport-connected.json").exists()
    else:
        assert unit["InvocationID"]==sys.argv[2]
        if SERVICE_STREAM:
            connected=read(RUN/"transport-connected.json")
            assert all(connected[k]==listener[k] for k in listener)
            assert not matches and not (RUN/"transport-result.json").exists()
            bridge=controller
            report["connected"]=connected
        else:
            bridge=live(read(DEST/"bridge-identity.json"),bargv)
            assert matches==[bridge["pid"]]
        if not SERVER_RAM:
            assert controller["VmRSS"] + bridge["VmRSS"] + (32<<20) < 8<<30
        request=dict(scope="timing-input-v1",run_name=RUN.name,invocation_id=unit["InvocationID"],
                     model_sha256=MODEL_SHA,compatibility_preservation_passed=True,at=time.time())
        # The controller sees either a fully written request or no request.
        tmp=RUN/"capture-request.prepared.json"
        with tmp.open("x") as f:
            json.dump(request,f);f.flush();os.fsync(f.fileno())
        assert time.time() < deadline, "capture deadline expired"
        os.link(tmp,RUN/"capture-request.json")
        report["requested"] = True
        report.update(bridge=bridge,request=request,request_sha256=hashlib.sha256(tmp.read_bytes()).hexdigest())
    print(json.dumps(report))


if __name__=="__main__":
    main()
