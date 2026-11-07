"""Ordinary commit/push on an isolated task worktree; never use the main index."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

REPO=Path('C:/pim_gemv')
OUT=REPO/'reports/pt5-oracle-20261107'
WORK=REPO/'.tmp/pt5-publication-20261107'
BRANCH='codex/pt5-oracle-20261107'
PREPARED='docs/change-log/2026-11-07-pt5-six-oracles-prepared.md'
HIDDEN=0x08000000 if sys.platform=='win32' else 0


def git(args,where=WORK,timeout=60):
    r=subprocess.run(['git','-C',str(where),*args],capture_output=True,text=True,encoding='utf8',timeout=timeout,creationflags=HIDDEN)
    if r.returncode:raise RuntimeError(f'git {args}: {r.stderr.strip()}')
    return r.stdout.strip()


def allowed(p,root):
    rel=p.relative_to(root).as_posix()
    if p.name.endswith('.writing') or p.name in ('publication.json',):return False
    if p.suffix=='.log':return 'build-evidence/' in rel or 'gate-evidence/' in rel
    return p.suffix in ('.py','.h','.cc','.inc','.json','.md','.cfg','.txt') or p.name in ('.gitignore','.gitattributes')


def main(stage='prepared'):
    assert stage in ('prepared','terminal')
    receipt=dict(at=time.time(),branch=BRANCH,stage=stage,status='local_saved_github_not_synced')
    try:
        if not WORK.exists():
            assert stage=='prepared'
            git(['worktree','add','--no-checkout','-b',BRANCH,str(WORK),'HEAD'],REPO)
            git(['read-tree','HEAD'])
            git(['restore','--source=HEAD','--worktree','--','CHANGELOG.md'])
        assert git(['branch','--show-current'])==BRANCH
        for rel in ('experiments/pt5-oracle-20261107','reports/pt5-oracle-20261107'):
            source=REPO/rel
            for p in source.rglob('*'):
                if not p.is_file() or not allowed(p,source):continue
                assert p.stat().st_size<16*1024**2,p
                target=WORK/rel/p.relative_to(source)
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        logs=[PREPARED]
        if stage=='terminal':
            terminal=json.loads((OUT/'terminal-log-path.json').read_bytes())['path']
            assert terminal.startswith('docs/change-log/') and terminal.endswith('-pt5-six-oracles-terminal.md') and '..' not in terminal
            logs.append(terminal)
        for rel in logs:
            target=WORK/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(REPO/rel,target)
        changelog=WORK/'CHANGELOG.md';text=changelog.read_text(encoding='utf8')
        section=(OUT/('changelog-'+stage+'.txt')).read_text(encoding='utf8')
        if section.splitlines()[0] not in text:
            at=text.index('\n## ')+1;text=text[:at]+section+'\n'+text[at:]
            changelog.write_text(text,encoding='utf8',newline='\n')
        git(['add','--','experiments/pt5-oracle-20261107','reports/pt5-oracle-20261107',*logs,'CHANGELOG.md'])
        staged=git(['diff','--cached','--name-only']).splitlines()
        assert all(p.startswith(('experiments/pt5-oracle-20261107/','reports/pt5-oracle-20261107/')) or p in logs+['CHANGELOG.md'] for p in staged)
        if staged:
            git(['-c','core.whitespace=blank-at-eol,space-before-tab,cr-at-eol,-blank-at-eof','diff','--cached','--check'])
            git(['commit','-m','Prepare five-level sampled six-Oracle campaign' if stage=='prepared' else 'Record five-level Oracle campaign terminal evidence'])
        head=git(['rev-parse','HEAD']);receipt.update(commit=head,files=len(staged))
        remote=git(['ls-remote','--heads','origin','refs/heads/'+BRANCH],timeout=30)
        if remote:
            ancestor=remote.split()[0]
            git(['fetch','--no-tags','origin',BRANCH],timeout=60)
            git(['merge-base','--is-ancestor',ancestor,head])
            receipt['verified_remote_ancestor']=ancestor
        else:receipt['verified_remote_branch_absent']=True
        git(['push','origin','HEAD:refs/heads/'+BRANCH],timeout=90)
        verified=git(['ls-remote','--heads','origin','refs/heads/'+BRANCH],timeout=30).split()[0]
        assert verified==head
        receipt.update(status='synced_exact_head',verified_head=verified)
    except BaseException as exc:
        receipt['error']=repr(exc)
    (OUT/('publication-'+stage+'.json')).write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(receipt,ensure_ascii=False))
    return receipt


if __name__=='__main__':main(sys.argv[1] if len(sys.argv)>1 else 'prepared')
