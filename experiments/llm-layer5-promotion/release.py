"""Release only this experiment's tmpfs scratch directories after independent local audit."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

MODELS=('smollm17','qwen7b')
def remote(model,scheme,expected):
    assert model in MODELS and scheme in ('promote','resident') and len(expected)==64
    root=Path('/dev/shm')/('pim-'+scheme+'-'+model+'-layer5-20261103-v1')
    assert root.resolve()==root and root.parent==Path('/dev/shm') and not root.is_symlink()
    status=subprocess.check_output(['systemctl','--user','show',root.name+'.service','-p','MainPID','-p','ActiveState','-p','LoadState'],text=True)
    assert 'MainPID=0' in status and 'ActiveState=inactive' in status and 'LoadState=not-found' in status
    if not root.exists():
        print(json.dumps(dict(service_state='inactive',main_pid=0,unit_released=True,scratch_absent=True,
                              already_absent=True,released_bytes=0,local_evidence_sha256=expected)))
        return
    assert root.is_dir()
    assert not (root/(model+'-layer-005.jsonl.gz')).exists()
    assert hashlib.sha256((root/'evidence.tgz').read_bytes()).hexdigest()==expected
    plan=json.loads((root/'manifest.json').read_bytes())
    allowed=set(plan['files'])|{'runs','build.json','complete.json','manifest.json','evidence.tgz','stock','experiment'}
    for name in ('runner','mmu','pim_pipeline'):
        for suffix in ('.cc','.o','.d'):allowed.add('variant-'+name+suffix)
    allowed.update({'stock.d','experiment.d'})
    if scheme=='resident':allowed.update({'baseline.walk','ideal.walk','ideal.order'})
    assert set(p.name for p in root.iterdir())<=allowed
    paths=list(root.rglob('*'))
    assert all(not p.is_symlink() and p.resolve().is_relative_to(root) for p in paths)
    total=sum(p.stat().st_size for p in paths if p.is_file())
    shutil.rmtree(root)
    assert not root.exists()
    print(json.dumps(dict(service_state='inactive',main_pid=0,unit_released=True,scratch_absent=True,released_bytes=total,evidence_sha256=expected)))

if __name__=='__main__':
    if sys.argv[1:2]==['--remote']:remote(*sys.argv[2:])
    else:
        from run_promotion import REPORT,check_walks,check_mix,verify
        from run_resident import DEST,check
        from replay_eviction import SSH,save,read
        assert sys.argv[1:] in ([],['--available'])
        for model in MODELS:
            for scheme,report,verify_case in [('promote',REPORT,verify),('resident',DEST,check)]:
                d=report/'raw'/model
                if (d/'released.json').exists():continue
                if sys.argv[1:]==['--available'] and not (d/'walk-witness.json').is_file():continue
                r=verify_case((d/'evidence.tgz').read_bytes(),model,read(d/'manifest.json'))
                assert r==read(report/(model+'.json'))
                check_walks(d,r)
                if scheme=='promote':check_mix(d,r)
                out=subprocess.run([*SSH,'python3 -B - --remote '+model+' '+scheme+' '+r['archive_sha256']],input=Path(__file__).read_bytes(),
                                   stdout=subprocess.PIPE,check=True,timeout=35)
                save(d/'released.json',json.loads(out.stdout))
