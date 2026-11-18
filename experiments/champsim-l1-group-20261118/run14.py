"""Run 14 real compression windows in the existing physical-core and memory envelope."""
import fcntl
import inspect
import os
import shlex
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from group_profiles import (BASE_BINARY,BINARY,CASES,CAPACITY,PARENT,PIPE,ROOT,SHARED,STRATA,WEIGHTS,check,
                            configs,load,matched,reference,sha,verify)

sys.path.extend([str(CAPACITY),str(SHARED),str(STRATA)])
from ram_workspace import GIB,HostMemoryReserveReached,available_memory,enter,monitored,save,timestamp
from strata_campaign import inspect_case,reference_jobs
from strata_feed import feed

CPUS={"a":22,"b":16,"c":20}
ALLOC={"LD_PRELOAD":"/usr/lib/x86_64-linux-gnu/libjemalloc.so.2",
       "MALLOC_CONF":"narenas:1,background_thread:false,dirty_decay_ms:0,muzzy_decay_ms:0"}

def locked_case(window,case):
    key=window+"--"+case
    fd=(ROOT/"locks"/key).open("a+b")
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        fd.close()
        return None
    if any((ROOT/folder/(key+".json")).exists() for folder in ("results","failures")):
        fd.close()
        return None
    return fd

def initializing(state,root=ROOT):
    if state.get("status")!="running":
        return False
    try:
        parts=Path(f"/proc/{state['pid']}/stat").read_text().rsplit(")",1)[1].split()
        if parts[0]=="Z" or int(parts[19])!=state["start_ticks"]: return False
    except (FileNotFoundError,ProcessLookupError):
        return False
    log=root/state["attempt"]/"sim.log"
    if not log.exists():
        return True
    with log.open("rb") as f:
        return b"STAGE511_PROGRESS" not in f.read(32768)

def prior_lane_running(lane):
    if lane=="a": return False  # Dedicated previously checked idle core 22; cores 16/20 are reused.
    unit="pim-pte-downstream-32b-"+lane+"-20261118"
    state=subprocess.check_output(["systemctl","--user","show",unit,"-p","ActiveState","--value"],text=True).strip()
    return state not in ("inactive","failed")

def claim(lane,state,identity):
    with (ROOT/"admission.lock").open("a+b") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        done=len(list((ROOT/"results").glob("*.json")))
        if done==14: return "complete",None
        if done+len(list((ROOT/"failures").glob("*.json")))==14: return "incomplete",None
        if prior_lane_running(lane): return "waiting_for_previous_core",None
        if available_memory()<33*GIB: return "waiting_memory",None
        if any(initializing(load(p)) for p in (ROOT/"lanes").glob("*.json") if p!=state):
            return "waiting_initialization",None
        for window in WEIGHTS:
            if not all((PARENT/"results"/(window+"--"+ref+".json")).exists() for ref in ("baseline","leaf-release")):
                continue
            for case in CASES:
                lease=locked_case(window,case)
                if lease is None: continue
                # All full-size replays share a short initialization admission
                # lock. It protects host memory during physical-map construction.
                admission=(PARENT/"admission.lock").open("rb")
                try:
                    fcntl.flock(admission,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    admission.close();lease.close()
                    return "waiting_initialization",None
                if available_memory()<33*GIB or any(initializing(load(p),PARENT) for p in (PARENT/"lanes").glob("*.json")):
                    admission.close();lease.close()
                    return "waiting_initialization",None
                folder=ROOT/"attempts"/window/case/str(time.time_ns())
                folder.mkdir(parents=True)
                row=dict(status="running",window=window,case=case,attempt=str(folder.relative_to(ROOT)),
                         accepted=done,time=timestamp(),**identity)
                save(state,row)
                return "running",(window,case,folder,lease,admission)
        return "waiting_for_pair_or_peer",None

def control(window,name):
    receipt=load(PARENT/"results"/(window+"--"+name+".json"))
    raw=(PARENT/receipt["attempt"]/"output.json").resolve()
    check(raw.is_relative_to(PARENT/"attempts") and receipt["binary_sha256"]==BASE_BINARY
          and receipt["output_sha256"]==sha(raw),"matched control integrity")
    return receipt,load(raw)["summary"]

def run_case(window,case,folder,cg,jobs,build):
    name=window+"-warm1"; job=jobs[name]
    base,base_summary=control(window,"baseline")
    leaf,leaf_summary=control(window,"leaf-release")
    off,cfg=configs(case)
    check(cfg.read_bytes()==off.read_bytes()+b"l1_stride_compression 1\n" and
          sha(off)==(leaf if case=="compression-release" else base)["config_sha256"] and
          sha(cfg)==build["short"][case]["config_sha256"],"mechanism-only configuration change")
    sim=["env",*(k+"="+v for k,v in ALLOC.items()),str(BINARY),str(PIPE),str(cfg),"-",str(folder/"output.json")]
    producer=[sys.executable,"-B",str(ROOT/"run14.py"),"feed",window,case,str(folder)]
    env={**os.environ,"PIM_HOST_ASYNC_TRACE":"0","PIM_HOST_TYPED_TRACE":"0",
         "PIM_HOST_INSTRUCTION_LIMIT":str(job["end"]-job["warmup_begin"])}
    runtime=monitored(["/bin/bash","-o","pipefail","-c",shlex.join(producer)+" | "+shlex.join(sim)],
                      folder/"sim.log",cg,env=env,state=folder/"runtime.json",label=window+"/"+case,
                      reserve_bytes=16*GIB,timeout=float("inf"))
    source=load(folder/"input.json")
    check(source==load(STRATA/name/"input.json") and source["submitted_sha256"]==base["input_sha256"]==
          leaf["input_sha256"],"ROI stream mismatch")
    formal=inspect_case(folder,job,base["layout_sha256"],l1_mshrs=8,stlb_mshrs=16,pending_queue=4,walkers=4)
    result=load(folder/"output.json")["summary"]
    verify(result,case); matched(result,base_summary); matched(result,leaf_summary)
    roi=result["measurement"]; m=roi["mmu"]; g=m["l1_stride_compression"]
    row=dict(window=window,case=case,weight=WEIGHTS[window],time=timestamp(),attempt=str(folder.relative_to(ROOT)),
             runtime=runtime,cycles=roi["cycles"],baseline_cycles=base["cycles"],leaf_only_cycles=leaf["cycles"],
             baseline_sha256=base["output_sha256"],leaf_only_sha256=leaf["output_sha256"],input_sha256=source["submitted_sha256"],
             config_sha256=sha(cfg),binary_sha256=build["binary_sha256"],layout_sha256=formal["layout_sha256"],
             output_sha256=formal["output_sha256"],warmup=roi["warmup_instructions"],instructions=roi["retired"],
             pim=roi["pim_instructions"],groups=g,peaks=result["mmu"]["l1_stride_peaks"],peak_l1=result["mmu"]["peak_l1_mshrs"],
             peak_stlb=result["mmu"]["peak_stlb_mshrs"],peak_pte_lines=result["mmu"]["peak_memory"],
             l1_full=m["l1_mshr_full_cycles"],stlb_full=m["stlb_mshr_full_cycles"],walks=m["walks"],
             pte_reads=m["memory_transactions"],cache_refusals=m["memory_port_rejections"],releases=m["leaf_wait"]["release_count"])
    save(folder/"accepted.json",row);save(ROOT/"results"/(window+"--"+case+".json"),row)

def worker(lane):
    check(lane in CPUS and ROOT==Path("/tmp/pim-l1-group-32b-20261118"),"workspace or lane")
    cg=enter("pim-l1-group-32b-"+lane+"-20261118")
    check(os.sched_getaffinity(0)=={CPUS[lane]} and int((cg/"memory.max").read_text())==20*GIB,"resource limits")
    for directory in ("locks","results","failures","lanes"):
        (ROOT/directory).mkdir(exist_ok=True)
    build=load(ROOT/"build.json");check(build["status"]=="passed" and sha(BINARY)==build["binary_sha256"],"build")
    check(sha(Path(inspect.getfile(feed)))=="f9519cbc0d60e9206adb1511ed9bcdb8e212a35f24fb616d103c0d09b045891b"
          and sha(Path(inspect.getfile(inspect_case)))=="4a34e40da8179fb366f749a65791e4199b5875160c2f9c36e7b222f1c420d0d5",
          "source feeder or checker changed")
    jobs=reference_jobs(); state=ROOT/"lanes"/(lane+".json")
    identity=dict(lane=lane,pid=os.getpid(),start_ticks=int(Path("/proc/self/stat").read_text().rsplit(")",1)[1].split()[19]))
    while True:
        status,work=claim(lane,state,identity)
        if work is None:
            save(state,dict(status=status,time=timestamp(),available=available_memory(),**identity))
            if status in ("complete","incomplete"): return
            time.sleep(12)
            continue
        window,case,folder,lease,admission=work
        stop=threading.Event()
        def release_after_map():
            try:
                while not stop.wait(.25):
                    log=folder/"sim.log"
                    if log.exists():
                        with log.open("rb") as f:
                            if b"STAGE511_PROGRESS" in f.read(32768): break
            finally:
                admission.close()
        guard=threading.Thread(target=release_after_map,daemon=True)
        guard.start()
        delay=0
        try:
            run_case(window,case,folder,cg,jobs,build)
        except HostMemoryReserveReached as exc:
            save(folder/"interruption.json",dict(time=timestamp(),available=exc.available,reserve_bytes=16*GIB))
            delay=40
        except Exception:
            failure=dict(window=window,case=case,time=timestamp(),attempt=str(folder.relative_to(ROOT)),error=traceback.format_exc())
            save(folder/"failure.json",failure);save(ROOT/"failures"/(window+"--"+case+".json"),failure)
        finally:
            stop.set();guard.join()
            lease.close()
        save(state,dict(status="between_cases",time=timestamp(),**identity))
        if delay:time.sleep(delay)

if __name__=="__main__":
    if sys.argv[1]=="feed":
        w,c,p=sys.argv[2],sys.argv[3],Path(sys.argv[4]).resolve()
        check(w in WEIGHTS and c in CASES and p.name.isdecimal() and p.parent==ROOT/"attempts"/w/c,"feeder target")
        feed(w+"-warm1",source_dir=STRATA,evidence_dir=p)
    else:
        worker(sys.argv[1])
