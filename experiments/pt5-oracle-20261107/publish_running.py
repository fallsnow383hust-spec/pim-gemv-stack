"""Publish the authenticated waiting stage using only the isolated task index."""
import json
import shutil
import time
from publish import REPO, OUT, WORK, BRANCH, PREPARED, allowed, git

RUNNING = 'docs/change-log/2026-11-07-pt5-six-oracles-running.md'


def main():
    receipt = dict(at=time.time(), branch=BRANCH, stage='running',
                   status='local_saved_github_not_synced')
    try:
        assert WORK.exists() and git(['branch', '--show-current']) == BRANCH
        assert not git(['diff', '--cached', '--name-only']), 'Unexpected staged files in task worktree'
        for rel in ('experiments/pt5-oracle-20261107', 'reports/pt5-oracle-20261107'):
            source = REPO / rel
            for p in source.rglob('*'):
                if not p.is_file() or not allowed(p, source):
                    continue
                if p.name == 'publication-running.json':
                    continue
                assert p.stat().st_size < 16 * 1024**2, p
                target = WORK / rel / p.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, target)
        for rel in (PREPARED, RUNNING):
            target = WORK / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / rel, target)
        section = (OUT / 'changelog-running.txt').read_text(encoding='utf8')
        target = WORK / 'CHANGELOG.md'
        contents = target.read_text(encoding='utf8')
        if section.splitlines()[0] not in contents:
            offset = contents.index('\n## ') + 1
            target.write_text(contents[:offset] + section + '\n' + contents[offset:],
                              encoding='utf8', newline='\n')
        paths = ['experiments/pt5-oracle-20261107', 'reports/pt5-oracle-20261107',
                 PREPARED, RUNNING, 'CHANGELOG.md']
        git(['add', '--', *paths])
        staged = git(['diff', '--cached', '--name-only']).splitlines()
        assert all(p.startswith(('experiments/pt5-oracle-20261107/',
                                 'reports/pt5-oracle-20261107/')) or
                   p in (PREPARED, RUNNING, 'CHANGELOG.md') for p in staged)
        assert not git(['diff', '--cached', '--name-only', '--diff-filter=D']), 'No deletions allowed'
        if staged:
            git(['-c', 'core.whitespace=blank-at-eol,space-before-tab,cr-at-eol,-blank-at-eof',
                 'diff', '--cached', '--check'])
            git(['commit', '-m', 'Record authenticated five-level Oracle service waiting for 32B'])
        head = git(['rev-parse', 'HEAD'])
        receipt.update(commit=head, files=len(staged))
        remote = git(['ls-remote', '--heads', 'origin', 'refs/heads/' + BRANCH], timeout=30)
        if remote:
            ancestor = remote.split()[0]
            git(['fetch', '--no-tags', 'origin', BRANCH], timeout=60)
            git(['merge-base', '--is-ancestor', ancestor, head])
            receipt['verified_remote_ancestor'] = ancestor
        else:
            receipt['verified_remote_branch_absent'] = True
        git(['push', 'origin', 'HEAD:refs/heads/' + BRANCH], timeout=90)
        verified = git(['ls-remote', '--heads', 'origin', 'refs/heads/' + BRANCH], timeout=30).split()[0]
        assert verified == head
        receipt.update(status='synced_exact_head', verified_head=verified)
    except BaseException as exc:
        receipt['error'] = repr(exc)
    (OUT / 'publication-running.json').write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
