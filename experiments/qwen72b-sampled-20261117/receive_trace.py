"""Receive the sampled stream on Windows. Publish only after independent server confirmation."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import traceback
from model_store import WORK, REPORT, need, save
from read_only_mount import REMOTE, ssh

CAP = 16 << 30
RESERVE = 32 << 30
def remote(identity, command):
    return subprocess.check_output([*ssh(identity),command],timeout=30)


def run(identity):
    name=WORK/'selected.jsonl.zst'
    partial=WORK/'selected.jsonl.zst.partial'
    need(not name.exists() and not partial.exists(),'existing capture requires inspection')
    need(shutil.disk_usage(WORK).free >= CAP+RESERVE,'insufficient Windows disk reserve')
    digest=hashlib.sha256()
    size=0
    proc=subprocess.Popen([*ssh(identity),'cd '+REMOTE+' && exec /usr/bin/python3 -B server_capture.py stream'],
                          stdout=subprocess.PIPE)
    try:
        with partial.open('xb') as target, closing(proc.stdout) as channel:
            tick=0
            while block:=channel.read(256<<10):
                size+=len(block)
                need(size<=CAP,'selected trace size exceeded 16 GiB')
                target.write(block)
                digest.update(block)
                if time.monotonic()>=tick:
                    need(shutil.disk_usage(WORK).free>=RESERVE,'Windows disk reserve reached')
                    save(WORK/'trace-receiver.json',dict(status='receiving',bytes=size,time=time.time()))
                    tick=time.monotonic()+5
            target.flush()
            os.fsync(target.fileno())
        need(proc.wait()==0 and size>0,'compression or SSH stream failed')
    finally:
        if proc.poll() is None:proc.terminate();proc.wait()
    for _ in range(24):
        check=remote(identity,f'cd {REMOTE} && if test -f capture/capture.json; then cat capture/capture.json; elif test -f capture-failure.json; then cat capture-failure.json; else echo null; fi')
        receipt=json.loads(check)
        if receipt is not None:break
        time.sleep(5)
    need(receipt and receipt.get('status')=='capture_complete','capture acceptance receipt missing')
    need((size,digest.hexdigest())==(receipt['archive']['bytes'],receipt['archive']['sha256']),'transfer digest mismatch')
    for file,expected in receipt['metadata_sha256'].items():
        need(file in ('markers.jsonl','inventory.json','workload.json','routing.json'),'unknown capture metadata')
        raw=remote(identity,f'cat {REMOTE}/capture/{file}')
        need(len(raw)<16<<20 and hashlib.sha256(raw).hexdigest()==expected,'invalid metadata '+file)
        (WORK/('72b-'+file)).write_bytes(raw)
    partial.rename(name)
    save(REPORT/'capture-receipt.json',receipt)
    save(WORK/'trace-receiver.json',dict(status='accepted',bytes=size,sha256=digest.hexdigest(),time=time.time()))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--identity',type=Path,required=True)
    args=parser.parse_args()
    try:run(args.identity)
    except Exception:
        save(WORK/'trace-receiver-failure.json',dict(time=time.time(),error=traceback.format_exc()))
        raise
