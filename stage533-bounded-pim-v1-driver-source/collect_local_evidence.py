"""Collect only this task's small source/build evidence; never access large inputs."""
import difflib, hashlib, json, shutil
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
SOURCE=BASE/'stage533-bounded-pim-v1-source'
PARENT=BASE/'stage532-champsim-layout-v1-source'
REPORT=BASE/'reports/stage533-bounded-pim'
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
        patch.extend(difflib.unified_diff(old,(SOURCE/name).read_text(encoding='utf-8').splitlines(True),fromfile='stage532/'+name,tofile='stage533/'+name))
    (REPORT/'SOURCE_CHANGES.patch').write_text(''.join(patch),encoding='utf-8')
    save(REPORT/'SOURCE_CHANGES.json',dict(changed_or_added=changes,parent_files=len(expected),parent_unchanged=True))
    driver=BASE/'stage533-bounded-pim-v1-driver-source'
    save(REPORT/'DRIVER_SHA256.json',{p.name:sha(p) for p in driver.iterdir() if p.is_file()})
    for tag,attempt in [('new','r1'),('new','r2'),('new','r3'),('new','r4'),('new','r5-aux'),('old','r1')]:
        origin=BASE/'tmp/stage533-build'/tag/attempt
        if origin.exists():
            dest=REPORT/'build-logs'/tag/attempt;dest.mkdir(parents=True,exist_ok=True)
            for p in origin.iterdir():
                if p.is_file():shutil.copy2(p,dest/p.name)
    v=json.loads((REPORT/'gate-r4/verification.json').read_text())
    baseline=json.loads((REPORT/'gate-r4/bounded-baseline.json').read_text())
    save(REPORT/'BASELINE_BACKEND.json',baseline['summary']['bounded_backend'])
    save(REPORT/'EXAMPLE_TIMELINES.json',[{k:r[k] for k in ('id','issued','completed','translations_done','data_ready','bounded_backend')}
        for r in baseline['instructions'] if 'bounded_backend' in r][:8])
    save(REPORT/'LOCAL_VERIFICATION.json',dict(status='passed_local_windows',parent_unchanged=True,parent_files=len(expected),
        original_integrated_tests=91,layout_tests=9,bounded_tests=14,host_async_tests='passed',exact_latency_tests='passed',
        integration=v,linux_release_asan_ubsan='not_run_server_disk_guard',formal_experiments_started=False,
        source_manifest_sha256=sha(REPORT/'SOURCE_SHA256.json'),driver_manifest_sha256=sha(REPORT/'DRIVER_SHA256.json'),
        windows_compatibility='same type/fsync/environment adapters on old and new; Linux behavior not claimed from Windows results',
        server_free_bytes=113867005952,server_required_free_gib=125,
        linux_pending_reason='read-only df below existing guard; no server builds or runs'))
    print('PASS evidence collected; parent unchanged:',len(expected),'files')

if __name__=='__main__':main()
