"""Check the local archive against this single completed tmpfs workspace, then release it."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time

ROOT=Path('/dev/shm/pim-llm-paired-pages-20261103-v3')
UNIT='pim-llm-paired-pages-20261103-v3.service'
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def on_host(manifest,release):
    # root is compiled into the script and cannot be nominated by a caller.
    assert ROOT.parent==Path('/dev/shm') and ROOT.resolve()==ROOT
    service=subprocess.run(['systemctl','--user','show',UNIT,'-p','LoadState','-p','ActiveState','-p','MainPID','-p','ControlGroup'],capture_output=True,text=True)
    props=dict(line.split('=',1) for line in service.stdout.splitlines())
    assert props['MainPID']=='0' and props['ActiveState']=='inactive' and not props['ControlGroup']
    cgroup=Path('/sys/fs/cgroup/user.slice')/f'user-{os.getuid()}.slice'/f'user@{os.getuid()}.service'/'app.slice'/UNIT
    assert not cgroup.exists()
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
        try:
            if proc.stat().st_uid!=os.getuid():continue
            assert str(ROOT).encode() not in (proc/'cmdline').read_bytes()
            assert not (proc/'cwd').resolve().is_relative_to(ROOT)
        except (PermissionError,FileNotFoundError,ProcessLookupError):continue
    if not ROOT.exists():
        return dict(utc=time.time(),service=props,cgroup_present=False,tmpfs='already_released')
    assert ROOT.stat().st_uid==os.getuid()
    assert subprocess.check_output(['findmnt','-n','-o','FSTYPE','--target',str(ROOT)],text=True).strip()=='tmpfs'
    nodes=list(ROOT.rglob('*'))
    assert all(not p.is_symlink() and p.stat().st_uid==os.getuid() and (p.is_file() or p.is_dir()) for p in nodes)
    actual={p.relative_to(ROOT).as_posix() for p in nodes if p.is_file()}
    expected=set(manifest['evidence'])|set(manifest['generated'])|set(manifest['inputs'])
    assert actual==expected,(actual-expected,expected-actual)
    for name,sha in manifest['evidence'].items():assert digest(ROOT/name)==sha,name
    for name,sha in manifest['inputs'].items():assert digest(ROOT/name)==sha,name
    assert json.loads((ROOT/'complete.json').read_bytes())==manifest['complete']
    assert json.loads((ROOT/'build.json').read_bytes())==manifest['build']
    assert digest(ROOT/'experiment')==manifest['build']['experiment']
    total=sum(p.stat().st_size for p in nodes if p.is_file())
    if release:
        for name in sorted(expected):(ROOT/name).unlink()
        for d in sorted((p for p in nodes if p.is_dir()),key=lambda p:len(p.parts),reverse=True):d.rmdir()
        ROOT.rmdir()
        assert not ROOT.exists()
    return dict(utc=time.time(),service=props,cgroup_present=False,checked_files=len(expected),
                archive_members_and_resource_log=len(manifest['evidence']),bytes=total,tmpfs='released' if release else 'verified')


def local(release):
    from remote_access import REPORT,read,save,remote
    raw=REPORT/'independent/raw'
    evidence={}
    for pack in sorted(raw.glob('*/*/evidence.tgz')):
        prefix=pack.parent.relative_to(raw).as_posix()
        with tarfile.open(pack) as t:
            for m in t.getmembers():
                assert m.isfile() and Path(m.name).name==m.name
                with t.extractfile(m) as f:evidence[prefix+'/'+m.name]=hashlib.file_digest(f,'sha256').hexdigest()
    assert len(list(raw.glob('*/*/accepted.json')))==16
    evidence['resources.jsonl']=digest(raw/'resources.jsonl')
    inputs=read(REPORT/'inputs.json')
    generated=['complete.json','gate-passed.json','gate.jsonl','inputs.json','build.json','stock','stock.d','experiment','experiment.d',
               'runner.cc','walk_delta.h','build.py','walks.h','paired_layout.h','instrument.py',
               'qwen7b-layer-005.jsonl.gz','smollm17-layer-005.jsonl.gz']
    generated += [f'variant-{unit}.{ext}' for unit in ('runner','mmu','pim_pipeline') for ext in ('cc','o','d')]
    manifest=dict(evidence=evidence,inputs=inputs,generated=generated,complete=read(raw/'complete.json'),build=read(REPORT/'build.json'))
    # Send the program on stdin. The project SSH location and the remote target are fixed.
    code=Path(__file__).read_text(encoding='utf8').rsplit('\nif __name__',1)[0]
    code+='\nprint(json.dumps(on_host('+repr(manifest)+','+repr(release)+')))\n'
    result=json.loads(remote('python3 -B -',input=code.encode(),capture_output=True,timeout=160).stdout)
    samples=[json.loads(line) for line in (raw/'resources.jsonl').read_bytes().splitlines()]
    assert len(samples)==manifest['complete']['peak']['samples'] and all(s['swap']==0 for s in samples)
    result.update(formal_cases=12,gate_cases=4,resource_samples=len(samples),zero_swap=True,
                  min_available_bytes=min(s['available'] for s in samples),
                  peak_rss_plus_tmpfs_bytes=max(s['rss']+s['ram'] for s in samples),
                  peak_tmpfs_bytes=max(s['ram'] for s in samples),resource_sha256=evidence['resources.jsonl'],
                  finished_epoch=manifest['complete']['utc'])
    from audit import AREA
    from check import rows
    d=AREA/'raw/qwen7b-full-4k'
    old=iter(rows(d/'baseline/walks.bin'));target=next(old,None);extra=Counter();vpns=set()
    for key in rows(d/'resident/walks.bin'):
        if key==target:target=next(old,None)
        else:
            assert target is None or key<target
            extra[key[1]&3]+=1;vpns.add(key[1]>>2)
    assert target is None and sum(extra.values())==read(REPORT/'accepted/qwen7b-full-4k/resident.json')['witness']['additional']
    result['qwen7b_4k_extra_walks']=dict(matrix=extra[1],vector=extra[2],distinct_4k_vpns=len(vpns))
    save(REPORT/('closeout.json' if release else 'pre-release.json'),result)
    print(json.dumps(result))

if __name__=='__main__':local(sys.argv[1:]==['--release'])
