"""Small completed evidence export; never archives binaries or generated traces."""
import argparse,hashlib,json,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('kind',choices=['native','sim','stride','segments']);a=ap.parse_args()
base=ROOT/'stride' if a.kind=='stride' else ROOT
result=base/('results.json' if a.kind=='stride' else a.kind+'-results.json')
assert json.loads(result.read_text())['status']=='passed'
files=set()
data=base/('sim-data' if a.kind in ('sim','segments') else 'native-data')
files.update(p for p in data.rglob('*') if p.is_file())
for d in (base/'runs').glob(('sim-' if a.kind in ('sim','segments') else 'native-')+'*'):
    if (d/'result.json').exists() or (d/'failure.json').exists():files.update(p for p in d.iterdir() if p.is_file())
for p in base.iterdir():
    if p.is_file() and p.suffix in ('.json','.cpp','.h','.py','.md'):files.add(p)
if a.kind in ('sim','segments'):files.add(ROOT/'layout.json')
assert all(p.stat().st_size<8*1024**2 and ROOT in p.resolve().parents for p in files)
assert len(files)<5000 and sum(p.stat().st_size for p in files)<96*1024**2
manifest={str(p.relative_to(base)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}
mp=base/(a.kind+'-manifest.json');mp.write_text(json.dumps(manifest,indent=2)+'\n')
archive=ROOT/(a.kind+'-evidence.tgz')
with tarfile.open(archive,'x:gz') as t:
    for p in sorted(files):t.add(p,arcname=str(p.relative_to(base)),recursive=False)
    t.add(mp,arcname=mp.name)
print(json.dumps({'kind':a.kind,'files':len(files),'bytes':archive.stat().st_size,
                  'sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}))
