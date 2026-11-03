"""Vary only the entry counts of the shared TLBs."""
import hashlib
from pathlib import Path

import build
import jobs

ROOT = Path(__file__).resolve().parent
GEOMETRIES = {'base':(64,1536), 'l1x2':(128,1536), 'stlbx2':(64,3072), 'bothx2':(128,3072),
              'l1x4':(256,1536), 'stlbx4':(64,6144), 'bothx4':(256,6144)}


def main():
    expected = jobs.read(ROOT/'expected.json')
    for name, digest in expected['files'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == digest, name
    m = jobs.read(ROOT/'manifest.json')
    for window in jobs.WINDOWS:
        spec = m['cases'][window]
        assert hashlib.sha256((ROOT/spec['file']).read_bytes()).hexdigest() == spec['sha256']
    jobs.snapshot()
    build.build()
    jobs.snapshot()
    for tag, geometry in GEOMETRIES.items():
        for window in jobs.WINDOWS:
            row = jobs.run_case(m,window,4,'off',binary='stock',gate=tag,tlb_entries=geometry)
            if tag == 'base':
                assert row['measurement_sha256'] == expected['baselines'][window], window
    jobs.save(ROOT/'complete.json',dict(cases=28,baselines=4,plan_sha256=expected['files']['PLAN.md']))


if __name__ == '__main__':
    main()
