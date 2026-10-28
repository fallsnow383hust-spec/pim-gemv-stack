"""Export only bounded completed pilot evidence, never binaries/model/trace inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile

ap=argparse.ArgumentParser();ap.add_argument('kind',choices=['native','sim']);args=ap.parse_args()
root=Path(__file__).resolve().parent
result=json.loads((root/(args.kind+'-results.json')).read_text())
assert result['status']=='passed'
paths=set((root/result.get('data_directory',args.kind+'-data')).rglob('*'))
paths={p for p in paths if p.is_file()}
for d in (root/'runs').glob(args.kind+'-*'):
    paths.update(p for p in d.iterdir() if p.is_file())
for name in [args.kind+'-results.json',args.kind+'-state.json','native-build.json',
             'build-gate.json','build-gate-r2.json','parametric-build-gate.json',
             'base-source.json','native_shape.cpp','perf_window.h']:
    if (root/name).is_file():paths.add(root/name)
for d in (root/'runs').iterdir():
    if (d/'result.json').exists() and any(s in d.name for s in ('ctest','parametric-build')):
        paths.update(p for p in d.iterdir() if p.is_file())
for name in ['source/source-manifest.json','source/source-manifest-r2.json','source/source-manifest-r3.json']:
    if (root/name).is_file():paths.add(root/name)
assert all(p.stat().st_size < 8*1024**2 and root in p.resolve().parents for p in paths)
assert sum(p.stat().st_size for p in paths)<48*1024**2
manifest={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
mp=root/(args.kind+'-export-manifest.json');mp.write_text(json.dumps(manifest,indent=2)+'\n')
archive=root/(args.kind+'-evidence.tgz')
with tarfile.open(archive,'x:gz') as tar:
    for p in sorted(paths):tar.add(p,arcname=str(p.relative_to(root)),recursive=False)
    tar.add(mp,arcname=mp.name)
print(json.dumps({'files':len(paths),'archive_bytes':archive.stat().st_size,
                  'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}))
