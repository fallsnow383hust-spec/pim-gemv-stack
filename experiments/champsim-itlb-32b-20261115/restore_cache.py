"""Return project-owned, byte-verified gem5 build objects to their original disk paths."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time
import tempfile

from prepare import ROOT, GIB, available, check, sha, save


GEM5 = Path.home()/'projects/pim-gemv-gem5-g1'
MICRO = GEM5/'upstream/gem5-fed0e07e930fecf1e73dce94dd44e69a5bf70c46/build/PIM_MICRO'
SHM = Path('/dev/shm')


def candidates():
    for name, key, prefix in [('pim-neighborhood-cache-20261111-r1','files','objects'),
                              ('pim-neighborhood-cache-20261111','files','objects'),
                              ('pim-mmu-aligned-cache-20261111','rows','files')]:
        root = SHM/name
        manifest = json.loads((root/'manifest.json').read_text())
        disk_root = Path(manifest['root'])
        check(disk_root in (GEM5, MICRO), 'unexpected build root')
        for item in manifest[key]:
            rel = Path(item['path'])
            if rel.suffix == '.o' and not rel.is_absolute() and '..' not in rel.parts:
                yield root/prefix/rel, disk_root/rel, item['sha256']
    root = SHM/'pim-gem5-objects-20261111-p1'
    for ram in sorted(root.rglob('*.o')):
        yield ram, MICRO/ram.relative_to(root), None


def same_source(ram, dst):
    if not dst.is_symlink() or not ram.exists() or ram.is_symlink():
        return False
    st = ram.lstat()
    return (ram.resolve() == ram and stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid()
            and st.st_nlink == 1 and dst.lstat().st_uid == os.geteuid()
            and dst.resolve() == ram and dst.parent.resolve().is_relative_to(GEM5))


def restore(ram, dst, expected):
    before = ram.stat()
    digest = sha(ram)
    check(expected is None or digest == expected, 'saved object hash mismatch')
    # Replace the disk symlink only after its regular copy is complete and verified.
    with tempfile.NamedTemporaryFile(prefix='.itlb-restore-', dir=dst.parent, delete=False) as f:
        temp = Path(f.name)
        with ram.open('rb') as raw:
            shutil.copyfileobj(raw, f, 2**20)
        f.flush()
        os.fsync(f.fileno())
    shutil.copystat(ram, temp)
    check(sha(temp) == digest and temp.stat().st_size == before.st_size, 'restored object differs')
    check(same_source(ram, dst) and ram.stat().st_mtime_ns == before.st_mtime_ns, 'object changed')
    temp.replace(dst)
    # Keep the old RAM pathname valid for every other symbolic alias. Until this
    # rename succeeds both original bytes and verified disk bytes are available.
    backlink = ram.with_name(ram.name+'.itlb-restore-link')
    backlink.symlink_to(dst)
    check(ram.stat().st_ino == before.st_ino and ram.stat().st_mtime_ns == before.st_mtime_ns,
          'RAM source was replaced')
    backlink.replace(ram)
    check(ram.resolve() == dst and sha(dst) == digest, 'object no longer reachable under both paths')
    return dict(bytes=before.st_size, sha256=digest, disk=str(dst), ram=str(ram),
                matched_previous_manifest=expected is not None)


def main():
    mem, disk = available()
    result = dict(before=dict(mem_available=mem,disk_free=disk), restored_files=0, restored_bytes=0)
    active = subprocess.check_output(['ps','-u',str(os.geteuid()),'-o','comm='],text=True).split()
    check(not any(x.startswith(('gem5','scons','ninja','cc1','pim_ooo')) for x in active),
          'project user has a compiler or simulator running')
    with (ROOT/'restored-objects.jsonl').open('x') as record:
        for ram, dst, expected in candidates():
            mem, disk = available()
            if mem >= 50.25*GIB:
                break
            if not same_source(ram, dst):
                continue
            size = ram.stat().st_size
            if disk - size < 33*GIB:
                break
            item = restore(ram, dst, expected)
            record.write(json.dumps(item)+'\n')
            record.flush()
            result['restored_files'] += 1
            result['restored_bytes'] += size
    mem,disk=available()
    result.update(after=dict(mem_available=mem,disk_free=disk),time=time.time())
    save(ROOT/'cache-restoration.json',result)
    print(json.dumps(result))


if __name__=='__main__':
    main()
