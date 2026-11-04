"""Plan a value-independent input check, or audit a new, completed capture.

This entry point never deploys, starts or retries a model/service. The plan's
argv belongs inside the protected capture controller after its usual preflight.
"""
import argparse
from datetime import datetime
import json
from pathlib import PurePosixPath

from timing_input import FIRST, ROUND2, require

LABEL = "qwen32b-first-v1"
PROFILE = "timing-input-v1"
RUN_NAME = "qwen32b-timing-input-v1"
WINDOWS_RUN = "qwen32b-timing-input-v2"
SERVER_RAM_RUN = "qwen32b-timing-input-v3"
SERVICE_STREAM_RUN = "qwen32b-timing-input-v4"
TIMING_RUNS = (RUN_NAME, WINDOWS_RUN, SERVER_RAM_RUN, SERVICE_STREAM_RUN)
MODEL_SHA = "15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132"
STACK = PurePosixPath("/home/xfy/projects/pim-gemv-stack-stage512-20260927")
INPUTS = STACK / "qwen32b-capture-20261102-v1"

def deadline_for(run_name):
    require(run_name in TIMING_RUNS, "unknown timing capture")
    return "2026-11-04T09:32:00Z" if run_name==SERVICE_STREAM_RUN else "2026-11-03T12:23:00Z"


def capture_plan(run_name=RUN_NAME):
    require(run_name in TIMING_RUNS, "unknown timing capture")
    dest = STACK / run_name / LABEL
    pin = "/home/xfy/projects/deps/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin"
    argv = [pin, "-t", INPUTS / "source/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so",
            "-native_boundaries", "1", "-sample_layers", "64", "-inventory_output", dest / "inventory.json",
            "-t", "4000000000", "-o", dest / "selected.fifo", "-marker_output", dest / "markers.jsonl",
            "--", INPUTS / "capture-build/stage513-decode", "--model", INPUTS / "Qwen2.5-32B-Instruct-bf16.gguf",
            "--prompt-token-ids", INPUTS / "qwen32b-prompt.ids", "--teacher-forcing-file", INPUTS / "qwen32b-teacher.ids",
            "--expected-prompt-tokens", "55", "--warmup", "1", "--measured", "1", "--kv-cache-f32",
            "--traced", "--output", dest / "workload.json", "--routing-output", dest / "routing.json"]
    return dict(profile=PROFILE, run_name=run_name, model_sha256=MODEL_SHA, standalone_launch=False,
                reference_run_required=False, logits_required=False, selected_only=True,
                capture_binary_sha256="a120c9b22f096770f1e1814b47faff17eb1e55d1bf6708e954ad5a0915c7adb1",
                pintool_sha256="41fb6faa3851bbf7fd42326b64972ed55478f38ef8de47e7cc2e86ada41219e0",
                capture_env={"PIM_STAGE512_NATIVE_GEMV": "1"},
                unset_env=["PIM_STAGE512_VERIFY_GEMV", "PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT"],
                capture_argv=list(map(str, argv)))


def receiver_guard(run_name):
    import local_common as common
    return common.check_deadline_and_disk if run_name in (WINDOWS_RUN, SERVER_RAM_RUN, SERVICE_STREAM_RUN) else common.guard


def authorized_root(run_name=RUN_NAME, *, receiving=False):
    import local_common as common
    if not __debug__:
        raise RuntimeError("resource and evidence checks require Python assertions")
    require(run_name in TIMING_RUNS, "unknown timing capture")
    root = FIRST.parent / run_name
    common.REPORT = root
    auth = json.loads((root / "AUTHORIZATION.json").read_bytes())
    require(auth["profile"] == PROFILE and auth["server_gguf_sha256"] == MODEL_SHA
            and auth["run_name"] == run_name and auth["max_capture_attempts"] == 1
            and auth["deadline_utc"] == deadline_for(run_name), "fresh timing-input scope")
    if run_name in (WINDOWS_RUN, SERVER_RAM_RUN, SERVICE_STREAM_RUN):
        require(auth["windows_receiver_ram_policy"] == "observe_only" and auth["selected_only"] is True,
                "Windows selected-stream authorization")
    if run_name in (SERVER_RAM_RUN, SERVICE_STREAM_RUN):
        require(auth["server_task_ram_policy"] == "observe_only" and auth["windows_audit_ram_policy"] == "observe_only",
                "capture RAM authorization")
    (receiver_guard(run_name) if receiving or run_name in (SERVER_RAM_RUN,SERVICE_STREAM_RUN) else common.guard)()
    return root


def receive(run_name=RUN_NAME):
    import sys
    root=authorized_root(run_name, receiving=True)
    # Account for the retained chunks from both small gates and the failed
    # receiver using existing receipts. Never walk or hash historical traces.
    previous = 0
    receipts = [FIRST / "small-compat-v1-transport.json", FIRST / "small-compat-v2-transport.json",
                ROUND2 / "capture-failure-evidence/receiver-result.json"]
    if run_name in (WINDOWS_RUN, SERVER_RAM_RUN, SERVICE_STREAM_RUN):
        receipts.append(FIRST.parent / RUN_NAME / "receiver-result.json")
    if run_name in (SERVER_RAM_RUN, SERVICE_STREAM_RUN):
        receipts.append(FIRST.parent / WINDOWS_RUN / "receiver-result.json")
    if run_name == SERVICE_STREAM_RUN:
        receipts.append(FIRST.parent / SERVER_RAM_RUN / "receiver-result.json")
        receipts.append(root / "transport-gate/small-service-stream-transport.json")
    for path in receipts:
        streams = json.loads(path.read_bytes())["streams"]
        for stream in streams.values():
            require(0 <= stream["bytes"] == sum(p["bytes"] for p in stream["parts"]), "prior trace accounting")
            previous += stream["bytes"]
    from receive_stream import main
    sys.argv[1:] = [LABEL, "selected"]
    extra={}
    if run_name==SERVICE_STREAM_RUN:
        from hashlib import sha256
        from service_transport import MAGIC,ssh_forward_command
        ready=json.loads((root/"receiver-admission.json").read_bytes())["server"]
        endpoint=ready["listener"]
        secret=(root/"transport-secret.bin").read_bytes()
        require(len(secret)==32 and sha256(secret).hexdigest()==endpoint["token_sha256"],"transport token identity")
        require(endpoint["invocation_id"]==ready["unit"]["InvocationID"] and endpoint["address"]=="127.0.0.1","service endpoint identity")
        extra=dict(ssh_argv=ssh_forward_command(endpoint["port"]),auth_bytes=MAGIC+secret,
                   expected_handshake={k:endpoint[k] for k in ("transport","token_sha256","invocation_id","controller_pid")})
    main(str(STACK / run_name), previous, resource_guard=receiver_guard(run_name),**extra)


def begin_audit(root, *, resume_control_frame=False, resume_record_schema=False):
    """Reserve one audit, or one diagnosed control-frame repair continuation."""
    marker = "timing-input-audit.once"
    failure = "timing-input-audit-failure.json"
    require(not (resume_control_frame and resume_record_schema), "choose one diagnosed repair")
    if resume_control_frame:
        require(root.name == SERVICE_STREAM_RUN and (root / marker).is_file(), "missing original v4 audit")
        original = json.loads((root / failure).read_bytes())
        diagnosis = json.loads((root / "audit-core-id-diagnosis.json").read_bytes())
        first = diagnosis["rows"][0]["row"]
        require(original["error"] == "KeyError('core_id')"
                and diagnosis["original_identity_expression_error"]["error"] == original["error"]
                and first["event"] == "SAMPLE_SEGMENT" and "core_id" not in first,
                "not the diagnosed control-frame checker failure")
        require(not (root / "timing-input-progress.json").exists()
                and not (root / "timing-input-acceptance.json").exists(), "original audit already advanced")
        marker = "timing-input-audit-control-frame-recovery.once"
        failure = "timing-input-audit-control-frame-recovery-failure.json"
    if resume_record_schema:
        require(root.name == SERVICE_STREAM_RUN and (root / marker).is_file()
                and (root / "timing-input-audit-control-frame-recovery.once").is_file(),
                "missing original v4 audit evidence")
        original = json.loads((root / failure).read_bytes())
        previous = json.loads((root / "timing-input-audit-control-frame-recovery-failure.json").read_bytes())
        diagnosis = json.loads((root / "audit-instruction-schema-diagnosis.json").read_bytes())
        examples = diagnosis["event_examples"]
        require(original["error"] == previous["error"] == "KeyError('core_id')"
                and "check_stream_header" in previous["traceback"]
                and all(examples[event]["row"]["event"] == event
                        and "core_id" not in examples[event]["row"]
                        and "thread_id" not in examples[event]["row"]
                        for event in ("SAMPLE_SEGMENT", "CPU_INSTR", "PIM_OP")),
                "not the diagnosed native-record schema failure")
        require(not (root / "timing-input-progress.json").exists()
                and not (root / "timing-input-acceptance.json").exists(), "prior audit already advanced")
        marker = "timing-input-audit-record-schema.once"
        failure = "timing-input-audit-record-schema-failure.json"
    with (root / marker).open("x") as lock:
        lock.write(PROFILE + "\n")
    return failure


def audit(run_name=RUN_NAME, *, resume_control_frame=False, resume_record_schema=False):
    import sys
    import local_common as common
    from timing_input import read_verified
    root = authorized_root(run_name)
    transport = json.loads((root / (LABEL + "-transport.json")).read_bytes())
    require(transport["status"] == "complete", "selected transport is not complete")
    # The controller/operator collects same-run sidecars and their remote SHA
    # after a clean process exit. Do not inspect old model or trace payloads.
    proof = json.loads((root / "capture-evidence-sha.json").read_bytes())
    require(proof["run"] == run_name, "wrong run")
    launch = read_verified(root / "qwen32b-capture/launch.json", proof["sha256"]["qwen32b-capture/launch.json"])
    require(launch["argv"] == capture_plan(run_name)["capture_argv"], "different capture binary, input or flags")
    result = read_verified(root / "qwen32b-capture/process-result.json", proof["sha256"]["qwen32b-capture/process-result.json"])
    require(result["status"] == "exited_zero" and result["returncode"] == 0, "capture did not finish")
    require(launch["started"] == result["started"] and 0 < result["ended"] - result["started"] <= 21600
            and result["ended"] < datetime.fromisoformat(deadline_for(run_name)).timestamp(), "capture budget")
    from hashlib import sha256
    for name in ("workload.json", "routing.json", "markers.jsonl", "inventory.json"):
        key = LABEL + "/" + name
        p = root / key
        require(0 < p.stat().st_size < 64 << 20 and sha256(p.read_bytes()).hexdigest() == proof["sha256"][key],
                "capture evidence digest: " + name)
    sys.path.insert(0, str(FIRST / "source/python-deps"))
    from audit_first_capture import main as verify
    failure_name = begin_audit(root, resume_control_frame=resume_control_frame, resume_record_schema=resume_record_schema)
    try:
        verify(timing_only=True, label=LABEL,
               resource_guard=common.check_deadline_and_disk if run_name in (SERVER_RAM_RUN,SERVICE_STREAM_RUN) else common.guard)
    except Exception as exc:
        import traceback
        common.save(failure_name, {"error": repr(exc), "traceback": traceback.format_exc()})
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "admit", "receive", "audit"))
    parser.add_argument("--resume-control-frame-audit", action="store_true",
                        help="continue the diagnosed v4 checker failure once, preserving its original evidence")
    parser.add_argument("--resume-record-schema-audit", action="store_true",
                        help="continue the diagnosed native-record schema repair once on the same completed input")
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--windows-archive", dest="run_name", action="store_const", const=WINDOWS_RUN)
    profiles.add_argument("--server-ram", dest="run_name", action="store_const", const=SERVER_RAM_RUN)
    profiles.add_argument("--service-stream", dest="run_name", action="store_const", const=SERVICE_STREAM_RUN)
    parser.set_defaults(run_name=RUN_NAME)
    args = parser.parse_args()
    run_name = args.run_name
    if ((args.resume_control_frame_audit or args.resume_record_schema_audit)
            and (args.mode != "audit" or run_name != SERVICE_STREAM_RUN)):
        parser.error("diagnosed audit recovery is only valid for v4 audit")
    if args.resume_control_frame_audit and args.resume_record_schema_audit:
        parser.error("choose one diagnosed repair")
    if args.mode == "plan":
        print(json.dumps(capture_plan(run_name), indent=2))
    elif args.mode == "admit":
        from local_common import resource_snapshot
        authorized_root(run_name, receiving=True)
        print(resource_snapshot()["available"])
    elif args.mode == "receive":
        receive(run_name)
    else:
        audit(run_name, resume_control_frame=args.resume_control_frame_audit,
              resume_record_schema=args.resume_record_schema_audit)
