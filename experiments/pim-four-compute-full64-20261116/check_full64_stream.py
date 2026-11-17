"""Compare file and streamed ITLB timing on the frozen 16K gate before full-token replay."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from full64_replay import BIN, COMBO, HOST_ENV, MMU, PIPE, ROOT, check_configs, envelope, inspect_variant
from full64_capture import RESERVE, at, need, save, sha, start_unit
from full_decode import raw_input
from oracle_worker import GATE
from ram_workspace import monitored

UNIT = 'pim-full64-stream-validation-20261117'
SMALL = ROOT/'small-validation'
GATE_SHA = '7893696a8cd55568b07dc9f91108fe4286d141b042b941b7fdb37a9597cc4e39'


def run():
    cg = envelope(UNIT, 14)
    check_configs()
    need(sha(GATE) == GATE_SHA, 'frozen test trace changed')
    SMALL.mkdir(mode=0o700)
    with gzip.open(GATE) as source:
        header = json.loads(next(source))
        vm = next(source)
        rows = source.readlines()
    n = header['host_instruction_limit']
    need(n == 16384 and len(rows) >= n, 'small gate population')
    pages = sorted({json.loads(row)['pc'] // 4096 * 4096 for row in rows[:n]})
    header['instruction_pages'] = [[1, base] for base in pages]
    payload = (json.dumps(header, separators=(',', ':'))+'\n').encode()+vm+b''.join(rows)
    archive = SMALL/'test.jsonl.zst'
    with archive.open('xb') as dst:
        subprocess.run(['zstd', '-q', '-c'], input=payload, stdout=dst, check=True)
    with raw_input([archive]) as src:
        need(src.read() == payload, 'zstd replay changed trace bytes')
    env = {**os.environ, **HOST_ENV, 'PIM_HOST_INSTRUCTION_LIMIT':str(n),
           'PIM_HOST_ASYNC_TRACE':'0','PIM_HOST_TYPED_TRACE':'0'}
    baseline = None
    results = {}
    for role, cfg in (('baseline', MMU), ('mshr-release', COMBO)):
        reference = None
        for mode in ('file', 'pipe'):
            out = SMALL/(role+'-'+mode+'.json')
            args = [str(BIN), str(PIPE), str(cfg), str(GATE) if mode == 'file' else '-', str(out)]
            if mode == 'pipe':
                args = ['bash', '-o', 'pipefail', '-c',shlex.join(['zstd','-q','-dc','--long=25',str(archive)])+' | '+shlex.join(args)]
            monitored(args, out.with_suffix('.log'), cg, env=env, timeout=300, reserve_bytes=RESERVE)
            summary = json.loads(out.read_bytes())['summary']
            if mode == 'file':
                reference = summary
            else:
                need(summary == reference, 'timing or accounting changed between file and pipe: '+role)
        if baseline is None:
            baseline = reference
        results[role] = inspect_variant(out, baseline, role)
    save(SMALL/'passed.json', dict(status='passed_stream_gate', time=at(), source_sha256=GATE_SHA,
         submitted_sha256=hashlib.sha256(payload).hexdigest(), instruction_pages=len(pages),
         warmup=header['measurement_begin_event_seq'], measured=n-header['measurement_begin_event_seq'],
         identical_file_and_stream_statistics=True, results=results))


if __name__ == '__main__':
    if sys.argv[1:] == ['start']:
        start_unit(UNIT, 14, Path(__file__).resolve(), 'run')
    elif sys.argv[1:] == ['run']:
        run()
