"""Read bounded GGUF headers and live resources; never scan model payloads."""
import collections
import json
import math
import os
from pathlib import Path
import shutil
import struct
import sys
import time

BASE = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
MODELS = {
    'smollm2-17b': '/home/xfy/projects/models/xeon-perf-additional-20261020/SmolLM2-1.7B-Instruct-bf16.gguf',
    'qwen25-7b': '/home/xfy/projects/models/xeon-perf-7b-20261021/Qwen2.5-7B-Instruct-bf16.gguf',
    'qwen25-14b': '/home/xfy/projects/models/xeon-perf-14b-20261021/Qwen2.5-14B-Instruct-bf16.gguf',
}
GIB = 1024**3

def header(path):
    with Path(path).open('rb') as f:
        def raw(n):
            if n < 0 or f.tell() + n > 32*1024**2:
                raise ValueError('GGUF metadata exceeds 32 MiB')
            b = f.read(n)
            if len(b) != n:
                raise ValueError('truncated GGUF metadata')
            return b
        def number(fmt):
            return struct.unpack('<'+fmt, raw(struct.calcsize('<'+fmt)))[0]
        def string():
            return raw(number('Q')).decode('utf-8')
        def value(kind, depth=0):
            if depth > 2:
                raise ValueError('nested GGUF metadata')
            if kind == 8:
                return string()
            if kind == 9:
                element, count = number('I'), number('Q')
                if count > 2_000_000:
                    raise ValueError('oversized array')
                for _ in range(count):
                    value(element, depth+1)
                return {'count':count}
            return number({0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}[kind])
        if raw(4) != b'GGUF' or number('I') != 3:
            raise ValueError('GGUFv3 required')
        nt, nk = number('Q'), number('Q')
        if nt > 100000 or nk > 10000:
            raise ValueError('excessive directory')
        fields = {}
        for _ in range(nk):
            key = string()
            fields[key] = value(number('I'))
        matrices = {}
        types = collections.Counter()
        for _ in range(nt):
            name, rank = string(), number('I')
            if rank > 4:
                raise ValueError('unsupported rank')
            dims = [number('Q') for _ in range(rank)]
            typ = number('I')
            number('Q')  # payload offset; do not seek to it
            types[str(typ)] += 1
            if rank >= 2:
                if rank != 2 or typ != 30:
                    raise ValueError('only dense BF16 matrices accepted')
                matrices[name] = dims
        arch = fields['general.architecture']
        gemvs = {n:d for n,d in matrices.items() if n != 'token_embd.weight'}
        if 'output.weight' not in gemvs:
            gemvs['output.weight (tied token embedding)'] = matrices['token_embd.weight']
        layers = fields[arch+'.block_count']
        if len(gemvs) != 7*layers+1 or any(d[0] % 32 for d in gemvs.values()):
            raise ValueError('unsupported dense GEMV shape contract')
        return dict(architecture=arch,layers=layers,tensor_types=dict(types),
                    metadata_bytes_read=f.tell(),model_bytes=Path(path).stat().st_size,
                    expected_gemv_calls_per_decode=len(gemvs),
                    expected_pim_tiles_per_decode=sum(math.ceil(d[0]/32)*math.ceil(d[1]/32) for d in gemvs.values()),
                    shapes=dict(collections.Counter('x'.join(map(str,d)) for d in gemvs.values())))

def main():
    sys.path.insert(0,str(BASE/'stage534-validation-r1/stage534-split-pim-v1-driver-source'))
    import linux_gate
    r = linux_gate.resources(BASE)
    models = {}
    for name,path in MODELS.items():
        h = header(path)
        stat = Path(path).stat()
        h['metadata'] = dict(bytes=stat.st_size,mtime_ns=stat.st_mtime_ns,device=stat.st_dev,inode=stat.st_ino)
        h['path'] = path
        ratio = h['expected_pim_tiles_per_decode']/1507392
        # Shape-scaled estimate, not measured new-model trace size or runtime.
        h['estimates'] = dict(pim_tile_ratio_to_stage535=ratio,
            full_8p8_native_gib=6.784897*ratio,full_8p8_mixed_gib=14.154614*ratio,
            pilot_1p1_both_gib=(6.784897+14.154614)*ratio/8,
            pilot_replay_hours_each=3.681*ratio/8)
        models[name] = h
    processes = []
    for d in Path('/proc').iterdir():
        if not d.name.isdigit():
            continue
        try:
            comm = (d/'comm').read_text().strip()
            if comm not in ('sniper-referenc','pim_ooo','decode','stage513-decode'):
                continue
            processes.append(dict(pid=int(d.name),comm=comm,cpus=sorted(os.sched_getaffinity(int(d.name)))))
        except (OSError,ProcessLookupError):
            pass
    print(json.dumps(dict(at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),resources=r,
        resources_gib={k:v/GIB for k,v in r.items()},models=models,active_compute=processes,
        existing_model_payload_rehashed=False),indent=2))

if __name__ == '__main__':
    main()
