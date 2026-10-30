"""Read an existing validated capture; retain global VM, PCs and dependencies."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

SEQ = re.compile(rb'"event_seq"\s*:\s*([0-9]+)')
PIM = re.compile(rb'"event"\s*:\s*"PIM_OP"')


def identity(path):
    s = Path(path).stat()
    return dict(path=str(path), size=s.st_size, mtime_ns=s.st_mtime_ns,
                inode=s.st_ino, device=s.st_dev)


def relocate(line, expected, warm):
    m = SEQ.search(line)
    if not m or int(m[1]) != expected:
        raise ValueError('source event sequence mismatch')
    b, count = SEQ.subn(lambda _: b'"event_seq":'+str(expected-warm).encode(), line)
    if count != 1:
        raise ValueError('duplicate event sequence')
    return b


def main():
    import resource
    settings = json.loads(Path(sys.argv[1]).read_text())
    job = json.loads(Path(sys.argv[2]).read_text())
    os.sched_setaffinity(0, {settings['producer_cpu']})
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    c = settings['contracts'][job['kind']]
    assert identity(c['trace']) == c['source_identity']
    warm, begin, end = (job[k] for k in ('warmup_begin', 'begin', 'end'))
    lookahead = int(end < c['job']['end'])
    header = dict(c['header'], measurement_begin_event_seq=begin-warm,
        host_instruction_limit=end-warm, decode_windows=[],
        sampling_policy='science-edge-plus-three-interior-strata-v1',
        scientific_interval=dict(begin=begin, end=end, warmup_begin=warm))
    h = hashlib.sha256()
    counts = dict(warm_cpu=0, warm_pim=0, measured_cpu=0, measured_pim=0, lookahead=0)
    emitted = 0
    started = time.monotonic()
    def emit(data):
        h.update(data)
        sys.stdout.buffer.write(data)
    emit(json.dumps(header, separators=(',', ':')).encode()+b'\n')
    emit(json.dumps(c['vm'], separators=(',', ':')).encode()+b'\n')
    with gzip.open(c['trace'], 'rb') as src:
        assert json.loads(next(src)) == c['header'] and json.loads(next(src)) == c['vm']
        for seq, line in enumerate(src):
            if seq % 1000000 == 0:
                print(json.dumps(dict(scanned=seq, emitted=emitted,
                    seconds=time.monotonic()-started)), file=sys.stderr, flush=True)
            if seq < warm:
                continue
            if seq == end and not lookahead:
                break
            if seq > end:
                break
            data = relocate(line, seq, warm)
            if seq == end:
                counts['lookahead'] += 1
            else:
                kind = 'pim' if PIM.search(line) else 'cpu'
                counts[('warm_' if seq < begin else 'measured_')+kind] += 1
            emit(data)
            emitted += 1
    sys.stdout.buffer.flush()
    assert emitted == end-warm+lookahead
    assert counts['lookahead'] == lookahead
    assert counts['measured_pim'] == job['expected_pim']
    assert counts['measured_pim']+counts['measured_cpu'] == end-begin
    assert identity(c['trace']) == c['source_identity']
    Path(job['producer_result']).write_text(json.dumps(dict(status='passed',
        job=job, counts=counts, emitted=emitted, stream_sha256=h.hexdigest(),
        source_identity=c['source_identity'], source_rehashed=False,
        seconds=time.monotonic()-started))+'\n')


if __name__ == '__main__':
    main()
