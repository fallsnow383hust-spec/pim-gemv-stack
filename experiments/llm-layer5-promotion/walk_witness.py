"""Independently compare actual walker identities locally; export only the receipt."""
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import time
import zlib

def remote(model):
    assert model in ('smollm17','qwen7b')
    root=Path('/dev/shm/pim-promote-'+model+'-layer5-20261103-v1')
    for _ in range(800):
        if (root/'ideal.walk').exists():break
        time.sleep(1)
    with (root/'baseline.walk').open('rb') as b,(root/'ideal.walk').open('rb') as i:
        for _ in range(800):
            if (root/'complete.json').exists():break
            time.sleep(1)
        assert (root/'complete.json').is_file()
        for handle in (b,i):
            compressed=zlib.compress(handle.read(),3)
            sys.stdout.buffer.write(struct.pack('<Q',len(compressed))+compressed)

def compare(data):
    f=io.BytesIO(data);sets=[]
    for _ in range(2):
        n,=struct.unpack('<Q',f.read(8)); payload=zlib.decompress(f.read(n))
        rows=sorted(struct.iter_unpack('<QQQ',payload)); assert len(rows)==len(set(rows))
        sets.append(set(rows))
    assert not f.read()
    b,i=sets
    sha=lambda rows:hashlib.sha256(b''.join(struct.pack('<QQQ',*r) for r in sorted(rows))).hexdigest()
    return dict(original=len(b),actual=len(i),missing=len(b-i),extra=len(i-b),baseline_sha256=sha(b),
                ideal_sha256=sha(i),missing_examples=[list(x) for x in sorted(b-i)[:6]],
                extra_examples=[list(x) for x in sorted(i-b)[:6]])

if __name__=='__main__':
    if sys.argv[1:2]==['--remote']:remote(sys.argv[2])
    else:
        from run_promotion import REPORT
        from replay_eviction import save,SSH
        import subprocess
        from concurrent.futures import ThreadPoolExecutor
        def get(model):
            d=REPORT/'raw'/model; target=d/'walk-witness.json'
            assert not target.exists()
            r=subprocess.run([*SSH,'python3 -B - --remote '+model],input=Path(__file__).read_bytes(),
                capture_output=True,timeout=1610,check=True)
            assert len(r.stdout)<3*1024**2
            report=compare(r.stdout); (d/'walks.local.z').write_bytes(r.stdout);save(target,report)
        with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(get,('smollm17','qwen7b')))
