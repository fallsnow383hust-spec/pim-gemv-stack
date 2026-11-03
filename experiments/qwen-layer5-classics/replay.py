"""Stage only accepted small windows; keep one SSH session through the result transfer."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
REPORT = REPO / 'reports/qwen-layer5-classics'
RAW = REPORT / 'raw'
PRIOR = REPO / 'reports/qwen-layer5-prefetch/raw'
BASE = REPO / 'experiments/qwen-layer5-prefetch'
NAME = 'pim-classic-layer5-20261103-v1'
SSH = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'UpdateHostKeys=no',
       '-o', 'IdentitiesOnly=yes', '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=15',
       '-i', 'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server', 'pim-server']


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    RAW.mkdir(parents=True, exist_ok=True)
    files = [HERE/'run.py', HERE/'classic.h', HERE/'ledger.py', REPORT/'PLAN.md', BASE/'build.py', BASE/'jobs.py',
             BASE/'walk_delta.h', REPO/'experiments/stage541-layer-sampling/validate_case.py',
             REPO/'reports/stage541-layer-sampling/evidence/runner.cc',
             REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg']
    manifest = read(PRIOR/'setup/manifest.json')
    small = [PRIOR/'setup'/manifest['cases'][name]['file'] for name in ('q7_early','q7_mid','s17_early','s17_mid')]
    files += [PRIOR/'setup'/name for name in ('manifest.json','qwen7b-config.json','smollm17-config.json')]
    proof = {'files':{p.name:sha(p) for p in files},
             'gates':{k:read(PRIOR/f'runs/q7_early-16-{k}/receipt.json')['measurement_sha256'] for k in ('off','next1')},
             'cpu':{s:read(PRIOR/f'runs/s17_mid-{s}-off/receipt.json')['cycles'] for s in ('4','16','1088')}}
    tile = RAW/'expected.json'
    tile.write_text(json.dumps(proof, indent=2)+'\n')
    archive = RAW/'inputs.tar'
    with tarfile.open(archive, 'w') as tar:
        for path in [*files, *small, tile]:
            tar.add(path, arcname=path.name)
    return archive


def submit(archive, raw, name):
    if not re.fullmatch(r'pim-[a-z0-9-]+', name):
        raise ValueError('Invalid experiment service name')
    remote = '/dev/shm/' + name
    result = raw/'outputs.tar.gz'
    # mkdir (without -p) and exclusive local handles protect all prior evidence.
    command = f"""set -eu
umask 077
test "$(awk '/MemAvailable:/ {{print $2}}' /proc/meminfo)" -ge 33554432
mkdir {remote}
cd {remote}
tar xf -
rc=0
systemd-run --user --unit={name} --collect --quiet --wait --pipe -p MemoryMax=5G -p MemorySwapMax=0 -p LimitAS=12G -p Nice=15 -p RuntimeMaxSec=2400 -p AllowedCPUs=2,6 taskset -c 6 python3 -Bu {remote}/run.py 1>&2 || rc=$?
python3 -B ledger.py
tar czf - --ignore-failed-read runs build.json complete.json ledger.json expected.json
exit "$rc"
"""
    with archive.open('rb') as source, result.open('xb') as out, (raw/'live.log').open('xb') as log:
        proc = subprocess.run([*SSH, command], stdin=source, stdout=out, stderr=log, timeout=2500)
        proc.check_returncode()


def main():
    submit(prepare(), RAW, NAME)


if __name__ == '__main__':
    main()
