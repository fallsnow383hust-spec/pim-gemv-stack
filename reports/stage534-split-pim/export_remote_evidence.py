"""Export this task's small validation evidence; no model or real trace access."""
from pathlib import Path
import hashlib
import json
import platform
import subprocess
import tarfile

root=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage534-validation-r1')
files=[];omitted={}
for name in ('logs-release-r1','logs-release-r2','logs-asan-r1',
             'release-split-gate-release-r2','asan-split-gate-asan-r1','legacy-gate-release-r2'):
    for p in (root/name).rglob('*'):
        if not p.is_file():continue
        if name.startswith('legacy-gate') and p.suffix=='.json' and p.name not in ('verification.json','layout.json','bounded-baseline.json') and not p.name.endswith('.config.json'):
            omitted[str(p.relative_to(root))]=dict(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        else:files.append(p)
for build in ('release','asan','release-mmu','asan-mmu'):
    files.append(root/build/'Testing/Temporary/LastTest.log')
assert all(p.is_relative_to(root) and p.is_file() and not p.is_symlink() for p in files)
assert sum(p.stat().st_size for p in files)<32*1024**2
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
toolchain=dict(kernel=platform.release(),machine=platform.machine(),python=platform.python_version(),
    gcc=subprocess.check_output(['g++','-dumpfullversion'],text=True).strip(),
    cmake=subprocess.check_output(['cmake','--version'],text=True).splitlines()[0],
    binaries={name:sha(root/name/'pim_ooo') for name in ('release','asan','parent-release')},
    patched_champsim={str(p.relative_to(root/'new-champsim')):sha(p)
        for p in sorted((root/'new-champsim').rglob('*')) if p.is_file()},
    omitted_legacy_outputs_retained_on_server=omitted)
release=root/'release-split-gate-release-r2';asan=root/'asan-split-gate-asan-r1'
compared=[]
for path in sorted(release.glob('*.json')):
    if path.name.endswith('.config.json') or path.name in ('layout.json','verification.json'):continue
    before=json.loads(path.read_text().replace(str(release),'GATE_DIRECTORY'))
    after=json.loads((asan/path.name).read_text().replace(str(asan),'GATE_DIRECTORY'))
    assert before==after, 'Release/ASan result mismatch: '+path.name
    compared.append(path.name)
toolchain['release_asan_equal_results']=compared
with (root/'toolchain-evidence.json').open('x') as f:json.dump(toolchain,f,indent=2)
files.append(root/'toolchain-evidence.json')
manifest={str(p.relative_to(root)):sha(p) for p in sorted(files)}
with (root/'evidence-sha256.json').open('x') as f:json.dump(manifest,f,indent=2)
files.append(root/'evidence-sha256.json')
archive=root/'validation-evidence-r1.tar.gz'
with tarfile.open(archive,'x:gz') as t:
    for p in sorted(files):t.add(p,arcname=str(p.relative_to(root)))
print(json.dumps(dict(files=len(files),bytes=archive.stat().st_size,sha256=sha(archive))))
