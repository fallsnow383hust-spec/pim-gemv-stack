"""Publish the new failure/correction and existing two-case acceptance evidence."""
import json
from pathlib import Path
import shutil
import time
from publish import git,REPO,OUT,TREE,BRANCH

def main():
    record=dict(time=time.time(),branch=BRANCH,status='local_saved_github_unsynced')
    try:
        assert git('branch','--show-current',cwd=TREE)==BRANCH
        assert not git('status','--porcelain',cwd=TREE)
        source=REPO/'experiments/four-route-resume-20261108'
        files=[source/n for n in ['collector_full.py','auth.py','owner.py','record_failure.py','publish_failure.py']]
        files += [OUT/n for n in ['full/collector_new.py','auth.py','owner.py','CURRENT_STATUS.json','REPORT.md','pt5/RESULTS.md']]
        files += [p for p in (OUT/'failure-20261108-1301').rglob('*') if p.is_file() and p.suffix in ('.json','.py','.txt')]
        files += [p for p in (OUT/'pt5/accepted').rglob('*') if p.is_file() and p.suffix in ('.json','.jsonl')]
        files += [REPO/'docs/change-log/2026-11-08-four-route-startup-failure.md']
        paths=[]
        for p in files:
            assert p.stat().st_size<8*1024**2,p
            rel=p.relative_to(REPO);dst=TREE/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dst);paths.append(rel.as_posix())
        section=(OUT/'failure-20261108-1301/changelog-section.txt').read_text('utf8')
        p=TREE/'CHANGELOG.md';body=p.read_text('utf8');at=body.index('\n## ')+1
        assert section.splitlines()[0] not in body
        p.write_text(body[:at]+section+body[at:],encoding='utf8',newline='\n');paths.append('CHANGELOG.md')
        git('add','--',*paths,cwd=TREE)
        assert set(git('diff','--cached','--name-only',cwd=TREE).splitlines())<=set(paths)
        git('-c','core.whitespace=blank-at-eol,-blank-at-eof,space-before-tab,cr-at-eol','diff','--cached','--check',cwd=TREE)
        git('commit','-m','Fix collector imports and record failed startup with two five-level acceptances',cwd=TREE)
        head=git('rev-parse','HEAD',cwd=TREE);record['commit']=head
        target='refs/heads/'+BRANCH
        options=['-c','http.lowSpeedLimit=1','-c','http.lowSpeedTime=15']
        prior=git(*options,'ls-remote','--heads','origin',target,cwd=TREE,timeout=35)
        if prior:
            previous=prior.split()[0];git('fetch','--no-tags','origin',target,cwd=TREE,timeout=45)
            git('merge-base','--is-ancestor',previous,head,cwd=TREE);record['remote_before']=previous
        git(*options,'push','origin',head+':'+target,cwd=TREE,timeout=90)
        verified=git(*options,'ls-remote','--heads','origin',target,cwd=TREE,timeout=35)
        assert verified.split()[0]==head
        record.update(status='synced_exact_head',independent_ls_remote=verified)
    except Exception as exc:
        record['error']=repr(exc)
    finally:
        (OUT/'publication-failure-close.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        print(json.dumps(record,ensure_ascii=False))
if __name__=='__main__':main()
