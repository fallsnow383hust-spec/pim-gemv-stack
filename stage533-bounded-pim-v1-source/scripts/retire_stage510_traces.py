#!/usr/bin/env python3
"""One-use, exact-target cleanup explicitly requested on 2026-09-27.

Keep model/source/results; archive small provenance before unlinking only the
four verified old SmolLM2 trace files. Never recursively delete a directory.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import tarfile
import time

BASE = Path('/home/xfy/projects/pim-gemv-stack-stage510/artifacts')
TARGETS = {
    'stage510/formal-8w32m-20260923/replay/mixed.jsonl.gz': 110814383036,
    'stage510/formal-8w32m-20260923/trace/cpu.trace.gz': 60365424854,
    'stage510/smoke-trace/cpu.trace': 69822890328,
    'stage510/smoke-replay/mixed.jsonl.gz': 8370096486,
}


def consumers():
    result = {}
    needle = str(BASE / next(iter(TARGETS)))
    for entry in Path('/proc').iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            args = (entry / 'cmdline').read_bytes().split(b'\0')
            args = [v.decode(errors='replace') for v in args if v]
        except (OSError, PermissionError):
            continue
        if needle not in args:
            continue
        # Restrict termination to the old suite or its exact replay executable.
        if ('run_stage511_suite.py' in ' '.join(args) or
                args[0] == str(BASE / 'stage511/build-20260925/native-release/pim_ooo')):
            result[int(entry.name)] = args
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    records = []
    for relative, expected in TARGETS.items():
        path = BASE / relative
        assert not path.is_symlink() and path.resolve() == path, path
        assert path.is_file() and path.stat().st_size == expected, path
        records.append({'path': str(path), 'bytes': expected, 'inode': path.stat().st_ino})
    found = consumers()
    plan = {'reason': 'User requested deletion of old traces and a new native capture',
            'files': records, 'logical_bytes': sum(x['bytes'] for x in records),
            'consumers': found, 'deleted': False}
    print(json.dumps(plan, indent=2), flush=True)
    if not args.execute:
        return
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output / 'cleanup-plan.json').open('x') as out:
        json.dump(plan, out, indent=2)
    # Stop the parent scheduler first, preventing it from launching new cases.
    ordered = sorted(found, key=lambda pid: 'run_stage511_suite.py' not in ' '.join(found[pid]))
    for pid in ordered:
        if consumers().get(pid) == found[pid]:
            os.kill(pid, signal.SIGTERM)
    for _ in range(50):
        if not consumers():
            break
        time.sleep(0.1)
    if consumers():
        raise RuntimeError('Old replay consumers remain; no trace has been deleted')
    roots = sorted({(BASE / r).parent for r in TARGETS} |
                   {BASE / 'stage511/formal-8w32m-20260926',
                    BASE / 'stage510/formal-8w32m-20260923'})
    targets = {BASE / r for r in TARGETS}
    archived = set()
    with tarfile.open(args.output / 'old-results-and-provenance.tar.gz', 'x:gz') as tar:
        for root in roots:
            for path in root.rglob('*'):
                if path in targets or path in archived or path.is_symlink() or not path.is_file():
                    continue
                if path.stat().st_size > 20 * 1024**2:
                    continue
                tar.add(path, arcname=str(path.relative_to(BASE)), recursive=False)
                archived.add(path)
    for record in records:
        path = Path(record['path'])
        stat = path.stat()
        assert not path.is_symlink() and path.resolve() == path
        assert stat.st_ino == record['inode'] and stat.st_size == record['bytes']
        path.unlink()
        record['deleted'] = True
        with (args.output / 'deletion-journal.jsonl').open('a') as out:
            out.write(json.dumps(record) + '\n')
    plan.update(deleted=True, archived_small_files=len(archived),
                disk_free_bytes=os.statvfs(BASE).f_bavail * os.statvfs(BASE).f_frsize,
                recovery='No trash copy; original instruction streams require recapture. Small provenance retained.')
    with (args.output / 'cleanup-result.json').open('x') as out:
        json.dump(plan, out, indent=2)
    print(json.dumps(plan, indent=2), flush=True)


if __name__ == '__main__':
    main()
