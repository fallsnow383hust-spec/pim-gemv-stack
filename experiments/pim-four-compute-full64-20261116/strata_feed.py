"""Replay the accepted continuous v12 window with the common 166-page code inventory."""
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path

from strata_campaign import CACHE, FIRST, ORIGINAL, WORK, check, code_pages, read, reference_jobs, save, sha
from send import candidates
from stream_native import Normalizer, make_header
from receive_stream import ChunkReader


def encoded(row):
    return (json.dumps(row, separators=(',', ':'))+'\n').encode()


def accept_parts():
    contract = read(WORK/'strata-contract.json')['raw']
    full = hashlib.sha256()
    identities = []
    for part in contract['parts']:
        path = WORK/'chunks'/part['file']
        h = hashlib.sha256()
        with path.open('rb') as f:
            for buf in iter(lambda: f.read(2**20), b''):
                full.update(buf)
                h.update(buf)
        check(path.stat().st_size == part['bytes'] and h.hexdigest() == part['sha256'], 'transferred part '+path.name)
        identities.append([path.name, path.stat().st_size, path.stat().st_mtime_ns])
    check(full.hexdigest() == contract['sha256'], 'compressed source digest')
    save(WORK/'input-ready.json',dict(sha256=full.hexdigest(),identities=identities))


def feed(name, *, source_dir=WORK, evidence_dir=None):
    jobs = reference_jobs()
    settings = read(ORIGINAL/'settings.json')
    spec = read(source_dir/'strata-contract.json')['inputs'][name]
    job = jobs[name]
    original_header = make_header(settings, job)
    pages = code_pages()
    new_header = encoded(dict(original_header, instruction_pages=pages))
    original = hashlib.sha256()
    current = hashlib.sha256()
    size = 0
    out = sys.stdout.buffer

    def body(data):
        nonlocal size
        original.update(data)
        current.update(data)
        size += len(data)
        out.write(data)

    if name == FIRST:
        with gzip.open(CACHE, 'rb') as inp:
            first = inp.readline()
            check(json.loads(first) == original_header, 'cached input header')
            original.update(first)
            size += len(first)
            current.update(new_header)
            out.write(new_header)
            for buf in iter(lambda: inp.read(2**20), b''):
                body(buf)
        counts = spec['counts']
    else:
        ready = read(source_dir/'input-ready.json')
        paths = []
        for filename, length, mtime in ready['identities']:
            path = source_dir/'chunks'/filename
            st = path.stat()
            check((st.st_size, st.st_mtime_ns) == (length,mtime), 'accepted raw part changed')
            paths.append(path)
        first = encoded(original_header)
        original.update(first)
        size += len(first)
        current.update(new_header)
        out.write(new_header)
        body(encoded(settings['vm_map']))
        normal = Normalizer(settings['remap'])
        warm, begin, end = (job[k] for k in ('warmup_begin', 'begin', 'end'))
        emitted = 0
        counts = dict(warm_cpu=0,warm_pim=0,measured_cpu=0,measured_pim=0,lookahead=0)
        pending = bytearray()
        with io.BufferedReader(ChunkReader(paths),buffer_size=2**20) as files, gzip.GzipFile(fileobj=files) as inp:
            for seq, line in candidates(inp, warm, end):
                check(seq == warm+emitted, 'gap or reordered instruction')
                pending.extend(normal.line(line, seq, warm))
                emitted += 1
                if seq == end:
                    counts['lookahead'] += 1
                else:
                    kind = 'pim' if b'"event":"PIM_OP"' in line else 'cpu'
                    counts[('warm_' if seq < begin else 'measured_')+kind] += 1
                if len(pending) >= 2**20:
                    body(pending)
                    pending.clear()
        if pending:
            body(pending)
        check(emitted == sum(spec['counts'].values()) and counts == spec['counts'], 'instruction population')
    out.flush()
    check(size == spec['plain_bytes'] and original.hexdigest() == spec['sha256'], 'historical normalized payload digest')
    destination = source_dir/name if evidence_dir is None else evidence_dir
    save(destination/'input.json',dict(normalized_original_sha256=original.hexdigest(),submitted_sha256=current.hexdigest(),
        normalized_original_bytes=size, global_instruction_pages=len(pages), counts=counts))


if __name__ == '__main__':
    if sys.argv[1:] == ['--accept-parts']:
        accept_parts()
    else:
        feed(sys.argv[1])
