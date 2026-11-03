"""Send one archived unit at a time and acknowledge each result after local verification."""
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

from evidence import HERE, HIST, REPORT, GEOMETRIES, audit_case, manifest

sys.path.insert(0, str(HERE.parent/'qwen-layer5-classics'))
from replay import SSH

NAME = 'pim-llm-seven-capacity-20261103-v1'
RAW = REPORT/'raw'


def save(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value,indent=1,allow_nan=False)+'\n',encoding='utf-8')
    temp.replace(path)


def main():
    m, files = manifest()
    RAW.mkdir(exist_ok=False)
    plan = RAW/'manifest.json'
    save(plan,m)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer,mode='w:gz') as tar:
        for name,path in {**files,'manifest.json':plan}.items():
            tar.add(path,arcname=name,recursive=False)
    bundle = buffer.getvalue()
    remote = '/dev/shm/'+NAME
    cmd = f"""set -eu
umask 077
test "$(awk '/MemAvailable:/ {{print $2}}' /proc/meminfo)" -ge 33554432
mkdir {remote}
cd {remote}
head -c {len(bundle)} | tar xzf -
exec systemd-run --user --unit={NAME} --quiet --wait --pipe --collect -p MemoryMax=5G -p MemorySwapMax=0 -p LimitAS=12G -p Nice=15 -p RuntimeMaxSec=43200 -p AllowedCPUs=2,6 taskset -c 6 python3 -Bu {remote}/worker.py
"""
    status = dict(pid=os.getpid(),name=NAME,started=datetime.now(timezone.utc).isoformat(),accepted=0)
    checkpoint = RAW/'status.json'
    save(checkpoint,status)
    with (RAW/'live.log').open('xb') as log, subprocess.Popen([*SSH,cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log) as ssh:
        def message(kind):
            line = ssh.stdout.readline()
            if not line:
                raise RuntimeError(f'SSH stream ended before {kind}, see live.log')
            obj = json.loads(line)
            assert obj['kind'] == kind
            return obj

        try:
            ssh.stdin.write(bundle)
            ssh.stdin.flush()
            built = message('built')['evidence']
            assert built['stock'] == m['stock']
            save(RAW/'build.json',built)
            for unit in m['order']:
                assert message('input')['unit'] == unit
                status.update(unit=unit,phase='upload')
                save(checkpoint,status)
                with (HIST/'traces'/m['cases'][unit]['file']).open('rb') as trace:
                    shutil.copyfileobj(trace,ssh.stdin,2**20)
                ssh.stdin.flush()
                baseline = None
                for tag in GEOMETRIES:
                    status.update(phase=tag)
                    save(checkpoint,status)
                    msg = message('case')
                    assert (msg['unit'],msg['tag']) == (unit,tag)
                    blob = base64.b64decode(msg['blob'],validate=True)
                    ident = f'{tag}-{unit}-4-off'
                    with (RAW/(ident+'.tar.gz')).open('xb') as file:
                        file.write(blob)
                    row = audit_case(blob,m,unit,tag)
                    if tag == 'base':
                        baseline = row['counts']
                    for key in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
                        assert row['counts'][key] == baseline[key]
                    save(RAW/(ident+'.json'),row)
                    status['accepted'] += 1
                    status['last'] = ident
                    save(checkpoint,status)
                    ssh.stdin.write((ident+'\n').encode())
                    ssh.stdin.flush()
            message('done')
            ssh.stdin.close()
            assert ssh.wait(timeout=60) == 0 and status['accepted'] == 98
            status.update(phase='complete',ended=datetime.now(timezone.utc).isoformat())
            save(checkpoint,status)
        except BaseException as exc:
            status.update(phase='interrupted',error=repr(exc))
            save(checkpoint,status)
            ssh.stdin.close()
            raise


if __name__ == '__main__':
    main()
