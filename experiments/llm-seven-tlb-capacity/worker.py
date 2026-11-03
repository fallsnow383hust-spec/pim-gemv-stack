"""Serve a fixed sequence of one-at-a-time inputs over the guarded SSH pipe."""
import base64
import contextlib
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

import build
import jobs
from geometry import GEOMETRIES

ROOT = Path(__file__).resolve().parent


def reply(kind, **fields):
    print(json.dumps(dict(kind=kind, **fields), separators=(',', ':')), flush=True)


def receive_trace(stream, spec):
    remaining = spec['bytes']
    assert 0 < remaining < 384 * 2**20
    sha = hashlib.sha256()
    path = ROOT / spec['file']
    with path.open('xb') as out:
        while remaining:
            chunk = stream.read(min(2**20, remaining))
            if not chunk:
                raise EOFError('input transfer interrupted')
            out.write(chunk)
            sha.update(chunk)
            remaining -= len(chunk)
    assert sha.hexdigest() == spec['sha256']
    return path


def main():
    m = jobs.read(ROOT/'manifest.json')
    for name, want in m['files'].items():
        assert build.sha(ROOT/name) == want, name
    jobs.snapshot()
    with contextlib.redirect_stdout(sys.stderr):
        build.build()
    built = jobs.read(ROOT/'build.json')
    assert built['stock'] == m['stock'], built
    reply('built', evidence=built)
    stream = sys.stdin.buffer
    for unit in m['order']:
        spec = m['cases'][unit]
        available, used, occupied = jobs.snapshot()
        assert occupied + spec['bytes'] < 512 * 2**20
        assert used + occupied + 2*spec['bytes'] < 8 * 2**30
        assert available - spec['bytes'] >= 32 * 2**30
        reply('input', unit=unit)
        trace = receive_trace(stream, spec)
        jobs.snapshot()
        for tag, geometry in GEOMETRIES.items():
            with contextlib.redirect_stdout(sys.stderr):
                row = jobs.run_case(m, unit, 4, 'off', 'stock', tag, overrides={'distance':4}, tlb_entries=geometry)
            if tag == 'base':
                assert row['measurement_sha256'] == spec['baseline'], unit
            payload = io.BytesIO()
            with tarfile.open(fileobj=payload, mode='w:gz') as archive:
                for f in sorted((ROOT/'runs'/row['id']).iterdir()):
                    archive.add(f, arcname=f.name, recursive=False)
            reply('case', unit=unit, tag=tag, blob=base64.b64encode(payload.getvalue()).decode())
            assert stream.readline().decode().strip() == row['id']
        trace.unlink()
    reply('done')


if __name__ == '__main__':
    main()
