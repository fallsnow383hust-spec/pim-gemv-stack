"""Publish this task's small files through an isolated ordinary Git branch."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

REPO=Path('C:/pim_gemv');OUT=REPO/'reports/four-route-resume-20261108'
TREE=REPO/'.tmp/four-route-publication-20261108';BRANCH='codex/four-route-resume-20261108'
LOG='docs/change-log/2026-11-08-four-route-resume.md'

def git(*args,cwd=REPO,timeout=60):
    p=subprocess.run(['git',*args],cwd=cwd,text=True,encoding='utf8',errors='replace',capture_output=True,timeout=timeout)
    if p.returncode:raise RuntimeError((p.stderr+p.stdout)[-2000:])
    return p.stdout.strip()
def main(stage='prepared'):
    publication=dict(time=time.time(),branch=BRANCH,status='local_saved_github_unsynced',stage=stage)
    try:
        if not TREE.exists():git('worktree','add','-b',BRANCH,str(TREE),'HEAD')
        assert git('branch','--show-current',cwd=TREE)==BRANCH
        pending=set(git('diff','--cached','--name-only',cwd=TREE).splitlines())|set(git('diff','--name-only',cwd=TREE).splitlines())|set(git('ls-files','--others','--exclude-standard',cwd=TREE).splitlines())
        assert all(p=='CHANGELOG.md' or p==LOG or p.startswith(('experiments/four-route-resume-20261108/','reports/four-route-resume-20261108/')) for p in pending),'Unrelated changes in publication worktree'
        source=REPO/'experiments/four-route-resume-20261108'
        files=list(source.glob('*.py'))+[REPO/LOG]
        for p in OUT.rglob('*'):
            if not p.is_file():continue
            rel=p.relative_to(OUT)
            if any(x in rel.parts for x in ('source','__pycache__')):continue
            if p.name in ('publication.json','source-provenance.json') or p.name.startswith('publication-'):continue
            if p.name in ('.gitignore','.gitattributes') or p.suffix in ('.py','.md','.json','.txt','.cfg','.cmd'):
                assert p.stat().st_size<8*1024**2,p
                # Per-case publication is limited to acceptance and compact metrics.
                if any(x in rel.parts for x in ('accepted','raw')) and p.name not in ('acceptance.json','metrics.json','paired-result.json','resource-audit.json') and p.parent.name!='accepted':continue
                files.append(p)
        # Hash metadata contains no key material or large-input hashes.
        files.append(OUT/'source-provenance.json')
        paths=[]
        for p in files:
            rel=p.relative_to(REPO);dst=TREE/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dst);paths.append(rel.as_posix())
        section=(OUT/'changelog-section.txt').read_text('utf8')
        log=TREE/'CHANGELOG.md';body=log.read_text('utf8')
        if section.splitlines()[0] not in body:
            index=body.index('\n## ')+1;body=body[:index]+section+body[index:];log.write_text(body,encoding='utf8',newline='\n')
        paths.append('CHANGELOG.md')
        git('add','--',*paths,cwd=TREE)
        staged=git('diff','--cached','--name-only',cwd=TREE).splitlines()
        assert set(staged)<=set(paths)
        # Frozen copied artifacts retain original CRLF and trailing newline bytes.
        git('-c','core.whitespace=blank-at-eol,-blank-at-eof,space-before-tab,cr-at-eol','diff','--cached','--check',cwd=TREE)
        if staged:git('commit','-m','Prepare four experiment continuations with verified resources and authentication gate' if stage=='prepared' else 'Record four-route continuation terminal evidence',cwd=TREE)
        head=git('rev-parse','HEAD',cwd=TREE);publication['commit']=head
        target='refs/heads/'+BRANCH
        remote=git('-c','http.lowSpeedLimit=1','-c','http.lowSpeedTime=15','ls-remote','--heads','origin',target,cwd=TREE,timeout=35)
        if remote:
            previous=remote.split()[0];publication['remote_before']=previous
            git('fetch','--no-tags','origin',target,cwd=TREE,timeout=45)
            git('merge-base','--is-ancestor',previous,head,cwd=TREE)
        git('-c','http.lowSpeedLimit=1','-c','http.lowSpeedTime=15','push','origin',head+':'+target,cwd=TREE,timeout=90)
        verified=git('-c','http.lowSpeedLimit=1','-c','http.lowSpeedTime=15','ls-remote','--heads','origin',target,cwd=TREE,timeout=35)
        assert verified.split()[0]==head
        publication.update(status='synced_exact_head',independent_ls_remote=verified,file_count=len(staged))
    except BaseException as exc:
        publication['error']=repr(exc)
        raise
    finally:
        (OUT/('publication.json' if stage=='prepared' else 'publication-'+stage+'.json')).write_text(json.dumps(publication,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        print(json.dumps(publication,ensure_ascii=False))

if __name__=='__main__':main(sys.argv[1] if len(sys.argv)>1 else 'prepared')
