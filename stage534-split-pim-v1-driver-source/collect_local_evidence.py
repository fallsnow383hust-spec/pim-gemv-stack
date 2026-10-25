"""Collect only this task's small source/build evidence; never access large inputs."""
import difflib, hashlib, json
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
SOURCE=BASE/'stage534-split-pim-v1-source'
PARENT=BASE/'stage533-bounded-pim-v1-source'
REPORT=BASE/'reports/stage534-split-pim'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,obj): p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

def main():
    expected=json.loads((REPORT/'PARENT_SOURCE_SHA256.json').read_text())
    assert {str(p.relative_to(PARENT)).replace('\\','/'):sha(p) for p in PARENT.rglob('*') if p.is_file()}==expected,'historical source changed'
    hashes={str(p.relative_to(SOURCE)).replace('\\','/'):sha(p) for p in SOURCE.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    save(REPORT/'SOURCE_SHA256.json',hashes)
    changes=[p for p,h in hashes.items() if expected.get(p)!=h]
    patch=[]
    for name in changes:
        old=(PARENT/name).read_text(encoding='utf-8').splitlines(True) if (PARENT/name).exists() else []
        patch.extend(difflib.unified_diff(old,(SOURCE/name).read_text(encoding='utf-8').splitlines(True),fromfile='stage533/'+name,tofile='stage534/'+name))
    (REPORT/'SOURCE_CHANGES.patch').write_text(''.join(patch),encoding='utf-8')
    save(REPORT/'SOURCE_CHANGES.json',dict(changed_or_added=changes,parent_files=len(expected),parent_unchanged=True))
    driver=BASE/'stage534-split-pim-v1-driver-source'
    save(REPORT/'DRIVER_SHA256.json',{p.name:sha(p) for p in driver.iterdir() if p.is_file()})
    # Build/test status is read from actual per-attempt logs by the report writer.
    # Source collection alone never marks an experiment or validation as passed.
    save(REPORT/'SOURCE_VERIFICATION.json',dict(parent_unchanged=True,parent_files=len(expected),
        source_manifest_sha256=sha(REPORT/'SOURCE_SHA256.json'),driver_manifest_sha256=sha(REPORT/'DRIVER_SHA256.json'),
        formal_experiments_started=False))
    print('PASS evidence collected; parent unchanged:',len(expected),'files')

if __name__=='__main__':main()
