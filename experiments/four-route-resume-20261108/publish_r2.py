"""Publish only this continuation's small runtime/evidence files, without binaries."""
import json
from pathlib import Path
import shutil
import time
from publish import git,REPO,TREE,BRANCH
OUT=REPO/'reports/four-route-resume-20261108-r2'
def main():
    receipt=dict(time=time.time(),branch=BRANCH,status='local_saved_github_unsynced')
    try:
        assert git('branch','--show-current',cwd=TREE)==BRANCH
        assert not git('status','--porcelain',cwd=TREE)
        files=list((REPO/'experiments/four-route-resume-20261108').glob('*r2.py'))
        files.append(REPO/'docs/change-log/2026-11-08-four-route-user-services-running.md')
        for p in OUT.rglob('*'):
            if not p.is_file() or p.name.startswith('publication'):continue
            if p.name in ('.gitattributes','.gitignore') or p.suffix in ('.py','.json','.cfg','.txt','.md'):
                if 'accepted' in p.parts and p.name not in ('acceptance.json','metrics.json','result.json','producer.json'):continue
                assert p.stat().st_size<8*1024**2,p
                files.append(p)
        paths=[]
        for p in files:
            rel=p.relative_to(REPO);dst=TREE/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dst);paths.append(rel.as_posix())
        p=TREE/'CHANGELOG.md';body=p.read_text('utf8');section=(OUT/'changelog-section.txt').read_text('utf8')
        assert section.splitlines()[0] not in body
        at=body.index('\n## ')+1;p.write_text(body[:at]+section+body[at:],encoding='utf8',newline='\n');paths.append('CHANGELOG.md')
        git('add','--',*paths,cwd=TREE)
        assert set(git('diff','--cached','--name-only',cwd=TREE).splitlines())<=set(paths)
        git('-c','core.whitespace=blank-at-eol,-blank-at-eof,space-before-tab,cr-at-eol','diff','--cached','--check',cwd=TREE)
        git('commit','-m','Resume four experiment routes with verified user services and advancing input',cwd=TREE)
        head=git('rev-parse','HEAD',cwd=TREE);receipt['commit']=head
        opts=['-c','http.lowSpeedLimit=1','-c','http.lowSpeedTime=15'];ref='refs/heads/'+BRANCH
        old=git(*opts,'ls-remote','--heads','origin',ref,cwd=TREE,timeout=35)
        if old:
            previous=old.split()[0];git('fetch','--no-tags','origin',ref,cwd=TREE,timeout=45)
            git('merge-base','--is-ancestor',previous,head,cwd=TREE);receipt['remote_before']=previous
        git(*opts,'push','origin',head+':'+ref,cwd=TREE,timeout=90)
        verified=git(*opts,'ls-remote','--heads','origin',ref,cwd=TREE,timeout=35)
        assert verified.split()[0]==head
        receipt.update(status='synced_exact_head',independent_ls_remote=verified)
    except Exception as exc:receipt['error']=repr(exc)
    finally:
        (OUT/'publication-running.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
