"""Retrieve only the new small outputs from the experiment's tmpfs directory."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile

RAW=Path(__file__).resolve().parents[2]/'reports/qwen-layer5-prefetch/raw'
REMOTE='/dev/shm/pim-layer5-prefetch-20261102-v2'
SSH=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','ServerAliveInterval=15','-o','StrictHostKeyChecking=yes',
     '-o','UpdateHostKeys=no','-o','IdentitiesOnly=yes','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server']
ARGS={'q7':'build.json runs/reference-q7_early-4-role1 runs/q7_early-* runs/q7_mid-* runs/q7_full-4-off failures/mixed-log',
      's17':'selection.json runs/s17_early-* runs/s17_mid-*',
      'core':'build.json complete.json selection.json runs failures',
      'extra':'ablations-complete.json ablations'}


def collect(phase):
    binary=RAW/(phase+'.tar.gz'); tmp=binary.with_suffix('.partial')
    with tmp.open('wb') as f:
        subprocess.run([*SSH,'cd '+REMOTE+' && tar -czf - '+ARGS[phase]],stdout=f,check=True,timeout=300)
    with tarfile.open(tmp,'r:gz') as pack:
        files=[x for x in pack.getmembers() if not x.isdir()]
        assert sum(x.size for x in files)<180*1024**2
        for file in files:
            rel=PurePosixPath(file.name); assert not rel.is_absolute() and '..' not in rel.parts and file.isfile() and file.size<5*1024**2
            assert (len(rel.parts)==1 and rel.name in ('build.json','selection.json','complete.json','ablations-complete.json')) or (
                len(rel.parts)==3 and rel.parts[0] in ('runs','ablations','failures') and rel.name in ('sim.log','audit.log','gzip.log','receipt.json','failure.json','output.json','mmu.cfg','config.json'))
            dest=RAW.joinpath(*rel.parts); dest.resolve().relative_to(RAW.resolve()); dest.parent.mkdir(exist_ok=True,parents=True)
            with pack.extractfile(file) as source:
                if dest.exists(): assert dest.read_bytes()==source.read(),'already-archived evidence changed'
                else:
                    staging=dest.with_suffix(dest.suffix+'.partial')
                    with staging.open('wb') as out: shutil.copyfileobj(source,out)
                    staging.replace(dest)
        for file in files:
            if not file.name.endswith('/receipt.json'): continue
            receipt=RAW/file.name; data=json.loads(receipt.read_bytes()); assert data['status']=='passed'
            assert hashlib.sha256(receipt.with_name('output.json').read_bytes()).hexdigest()==data['output_sha256']
    tmp.replace(binary);print(phase,len(files),'files',binary.stat().st_size,'compressed bytes')


if __name__=='__main__':collect(sys.argv[1])
