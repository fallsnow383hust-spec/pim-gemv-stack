"""Restore archived gem5 executable(s) only while the baseline is awaiting RAM."""
import json
import os
from pathlib import Path
import time

from prepare import ROOT, GIB, available, check, read, save
from restore_cache import GEM5, SHM, same_source, restore


def main():
    cache=SHM/'pim-mmu-aligned-cache-20261111'
    manifest=read(cache/'manifest.json')
    check(Path(manifest['root'])==GEM5,'archived root')
    choices={'build-attempts/x86-base-v1/previous-gem5.opt',
             'deployment-g3-layer001-warm1-20261110-v1/gem5.opt',
             'deployment-g3-layer001-warm1-20261110-v2/gem5.opt'}
    records=[]
    result=dict(before=available(),records=records)
    for row in sorted((r for r in manifest['rows'] if r['path'] in choices),key=lambda r:r['bytes']):
        waiting=read(ROOT/'formal-state.json')
        mem,disk=available()
        if waiting.get('status')!='waiting_resources' or waiting.get('case')!='baseline' or mem>=50*GIB:
            break
        ram,dst=cache/'files'/row['path'],GEM5/row['path']
        if not same_source(ram,dst) or disk-row['bytes']<33*GIB:
            continue
        # Only historical executables in this manifest. Keep every alias valid.
        stat_id=(ram.stat().st_dev,ram.stat().st_ino)
        for p in Path('/proc').glob('[0-9]*/exe'):
            try:
                st=p.stat()
            except OSError:
                continue
            check((st.st_dev,st.st_ino)!=stat_id,'archived executable in use')
        records.append(restore(ram,dst,row['sha256']))
        check(all((GEM5/a).resolve()==dst for a in row['aliases']),'alias restoration')
        save(ROOT/'build-cache-restoration.json',dict(result,after=available(),time=time.time()))
        time.sleep(6)
    save(ROOT/'build-cache-restoration.json',dict(result,after=available(),time=time.time()))


if __name__=='__main__':
    main()
