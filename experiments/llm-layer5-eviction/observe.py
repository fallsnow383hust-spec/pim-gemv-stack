"""Replay the frozen baseline with taps at actual cache replacement and admitted demand."""
import hashlib
import os
from pathlib import Path
import build
import jobs

ROOT=Path(__file__).resolve().parent


def instrument(src):
    text=build.replace_once(src.decode(),'  table_.freeze();','  eviction::observer().demand(r,cycle_);\n  table_.freeze();')
    for cache,level in [('l1_',0),('stlb_',1)]:
        for operand,count in [('*op.result',2 if level==0 else 1),('*op->result',1)]:
            anchor=f'{cache}.insert({operand})'
            assert text.count(anchor)==count
            text=text.replace(anchor,f'eviction::insert({level},{cache},{operand},cycle_)')
        assert f'{cache}.insert(' not in text
    return ('#include "eviction.h"\n'+text).encode()


def main():
    manifest=jobs.read(ROOT/'manifest.json')
    unit,=manifest['order']
    spec=manifest['cases'][unit]
    for name,digest in manifest['files'].items():
        assert build.sha(ROOT/name)==digest,name
    with (ROOT/spec['file']).open('rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()==spec['sha256']
    producer,simulator=manifest['cpus']
    assert os.sched_getaffinity(0)=={producer,simulator}
    jobs.snapshot()
    build.build(mmu_observer=instrument)
    assert jobs.read(ROOT/'build.json')['stock']==manifest['stock']
    row=jobs.run_case(manifest,unit,4,'off',binary='experiment',overrides={'distance':4},
                      producer_cpu=producer,simulator_cpu=simulator)
    assert row['measurement_sha256']==spec['baseline']
    jobs.save(ROOT/'complete.json',dict(unit=unit,row=row))


if __name__=='__main__': main()
