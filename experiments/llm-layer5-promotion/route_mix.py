"""Summarize baseline routes while the paired run uses them; never reads the trace."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import sys
import time

def measure(buf):
    off=0; hist=Counter(); owners=Counter(); totals=Counter(); n=0
    while off<len(buf):
        _,k=struct.unpack_from('<QQ',buf,off);off+=16
        v=buf[off:off+k];off+=k
        assert len(v)==k and k and set(v)<={0,1,3,4,5,7}
        c=Counter(v);totals.update(c);hist[c[3]+c[7]]+=1;owners[c[3]]+=1;n+=1
    assert off==len(buf)
    return dict(instructions=n,by_number_walk_path_pages=dict(sorted(hist.items())),
                by_number_independent_walks=dict(sorted(owners.items())),route_counts=dict(sorted(totals.items())),
                baseline_routes_sha256=hashlib.sha256(buf).hexdigest())

def remote(model):
    if model not in ('smollm17','qwen7b'):raise ValueError(model)
    root=Path('/dev/shm/pim-promote-'+model+'-layer5-20261103-v1')
    ready=root/'runs'/('baseline-'+model+'-layer-005-4-off')/'receipt.json'
    for _ in range(660):
        if ready.is_file():break
        time.sleep(1)
    assert ready.is_file()
    print(json.dumps(measure((root/'routes.bin').read_bytes()),separators=(',',':')))

if __name__=='__main__':
    if sys.argv[1:] and sys.argv[1]=='--remote':
        remote(sys.argv[2])
    else:
        from run_promotion import REPORT
        from replay_eviction import save,SSH
        from concurrent.futures import ThreadPoolExecutor
        import subprocess
        def get(model):
            p=REPORT/'raw'/model/'route-mix.json'
            assert not p.exists()
            out=subprocess.run([*SSH,'python3 -B - --remote '+model],
                input=Path(__file__).read_bytes(),capture_output=True,timeout=690,check=True)
            save(p,json.loads(out.stdout))
        with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(get,('smollm17','qwen7b')))
