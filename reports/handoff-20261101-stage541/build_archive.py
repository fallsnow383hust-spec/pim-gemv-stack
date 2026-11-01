"""Build this frozen handoff once, reading only explicit small-file selections.

No network, experiment launch, source mutation, recursive input scan, or deletion.
The ZIP and package/ stay local. PUBLICATION.json is a later external receipt.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
SOURCE_HEAD = 'a3534a444e5c1c2417ca735fde5c0ca5480e8095'
ZIP_NAME = 'pim-gemv-handoff-stage541-20261101.zip'
MAX_FILE = 16 * 1024**2
MAX_TOTAL = 64 * 1024**2


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_small(path):
    assert path.is_file() and not path.is_symlink(), path
    assert path.stat().st_size <= MAX_FILE, path
    data = path.read_bytes()
    assert len(data) <= MAX_FILE, path
    return data


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    assert not (OUT / ZIP_NAME).exists(), 'Archive already exists; do not overwrite a published snapshot.'
    assert not (OUT / 'MANIFEST.json').exists(), 'Manifest already exists.'
    checkpoint = json.loads(read_small(OUT / 'FROZEN_CHECKPOINT.json'))
    validation = json.loads(read_small(OUT / 'FROZEN_VALIDATION.json'))
    completed = checkpoint['state']['completed']
    assert checkpoint['formal_validated'] == validation['formal_cases'] == 84
    assert len(completed) == 86
    assert {r['label'] for r in validation['rows']} == {r['label'] for r in completed}
    assert not validation['all_formal_cases_complete']
    payload = {}
    provenance = {}

    def add_bytes(name, data, source):
        assert name not in payload, name
        assert len(data) <= MAX_FILE, name
        payload[name] = data
        provenance[name] = source

    def add_file(relative):
        path = ROOT / relative
        add_bytes('package/repository/' + relative, read_small(path), relative)

    handoff_files = ['HANDOFF.md', 'NEW_CHAT_PROMPT.txt', 'SOURCE_INDEX.md', 'STATUS.json',
                     'FROZEN_CHECKPOINT.json', 'FROZEN_VALIDATION.json',
                     'PREEXISTING_TRACKED_CHANGES.txt', 'build_archive.py']
    for name in handoff_files:
        add_bytes(name, read_small(OUT / name), OUT.relative_to(ROOT).as_posix() + '/' + name)

    # Freeze the index from the last published head plus only this task's new entry.
    old = subprocess.check_output(['git', 'show', SOURCE_HEAD + ':CHANGELOG.md'], cwd=ROOT).decode('utf-8')
    current = read_small(ROOT / 'CHANGELOG.md').decode('utf-8')
    start = current.index('## 2026-11-01 · Stage541持续实验迁移交接')
    end = current.index('## 2026-11-01 · Stage541首层两种预热八项完成', start)
    index = old[:old.index('## ')] + current[start:end] + old[old.index('## '):]
    add_bytes('package/repository/CHANGELOG.md', index.encode('utf-8'),
              'git:' + SOURCE_HEAD + ':CHANGELOG.md plus this handoff entry only')
    add_bytes('package/repository/AGENTS.md', subprocess.check_output(
        ['git', 'show', SOURCE_HEAD + ':AGENTS.md'], cwd=ROOT), 'git:' + SOURCE_HEAD + ':AGENTS.md')

    for folder in ['experiments/stage541-layer-sampling', 'experiments/stage542-science-sampling',
                   'experiments/stage539-full-model']:
        # These specific directories contain small source, never model/trace inputs.
        dirty = subprocess.check_output(['git', 'diff', '--name-only', '--', folder], cwd=ROOT)
        assert not dirty.strip(), ('Do not package unrelated working-tree changes', folder)
        tracked = subprocess.check_output(['git', 'ls-files', folder], cwd=ROOT).decode().splitlines()
        for relative in tracked:
            if Path(relative).suffix in {'.py', '.cc', '.json', '.md'} and '/' not in relative[len(folder)+1:]:
                add_file(relative)

    base = 'reports/stage541-layer-sampling/'
    for name in ['PLAN.md', 'POLICY.json', 'MONITOR.md', 'REPORT.md',
                 'smollm17-expected.json', 'smollm17-plan.json', 'smollm17-settings.json', 'smollm17-gate.json',
                 'qwen7b-expected.json', 'qwen7b-plan.json', 'qwen7b-settings.json', 'qwen7b-gate.json',
                 'resume-launch-20261101.json', 'collector-launch-resume-20261101.json',
                 'build-check.json', 'input-identity-repair-validation.json', 'collector-errors.jsonl']:
        add_file(base + name)
    for relative, frozen in [('CHECKPOINT.json', 'FROZEN_CHECKPOINT.json'), ('validation.json', 'FROZEN_VALIDATION.json')]:
        add_bytes('package/repository/' + base + relative, read_small(OUT / frozen), frozen + ' (frozen copy)')
    for p in sorted((ROOT / base / 'milestones').glob('*.json')):
        add_file(p.relative_to(ROOT).as_posix())

    # Result/output/producer/config hashes bind the frozen set to original evidence.
    case_files = ['config.json', 'job.json', 'launch.json', 'metrics.json', 'output.json', 'producer.json', 'result.json']
    verified = []
    for item in completed:
        case = ROOT / base / 'evidence/runs' / item['label']
        result_bytes = read_small(case / 'result.json')
        assert sha(result_bytes) == item['result_sha256'], item['label']
        result = json.loads(result_bytes)
        assert result['status'] == 'validated' and result['all_children_reaped']
        assert result['simulator_returncode'] == result['producer_returncode'] == 0
        for name in ('config', 'producer', 'output'):
            assert sha(read_small(case / (name + '.json'))) == result[name + '_sha256'], (item['label'], name)
        for name in case_files:
            add_file((case / name).relative_to(ROOT).as_posix())
        if item['label'].startswith('qwen7b-layer-005-w1-'):
            for name in ('simulator.log', 'producer.log'):
                add_file((case / name).relative_to(ROOT).as_posix())
        verified.append({'label': item['label'], 'result_sha256': sha(result_bytes)})

    for folder, names in {
        'reports/stage542-science-sampling': ['PLAN.md', 'POLICY.json', 'MONITOR.md', 'REPORT.md',
            'CHECKPOINT.json', 'validation.json', 'resource-audit.json', 'resource-profile.json'],
        'reports/stage539-full-model': ['REPORT.md', 'MICROARCH_METRICS.md'],
        'reports/stage540-sampled-traces': ['REPORT.md'],
        'reports/experiment-guide-paired-20261022': ['README.md'],
        'reports/xeon-asap-utopia-20261022': ['REPORT.md'],
    }.items():
        for name in names:
            add_file(folder + '/' + name)
    for name in ['paired-completion-2026-10-22', 'phase-a-2026-10-21', 'gemv-only-2026-10-20',
                 'gemv-large-2026-10-22', 'scientific-2026-10-20', 'asap-utopia-2026-10-22']:
        add_file('standalone/xeon-llm-perf/reports/' + name + '/REPORT.md')
    for p in sorted((ROOT / 'docs/change-log').glob('2026-11-01-stage541-*.md')):
        add_file(p.relative_to(ROOT).as_posix())
    for name in ['2026-10-31-stage541-542-status-reconciled.md', '2026-10-30-stage542-science-parallel-sampling.md']:
        add_file('docs/change-log/' + name)

    total = sum(map(len, payload.values()))
    assert total <= MAX_TOTAL, total
    files = [{'path': name, 'bytes': len(data), 'sha256': sha(data), 'source': provenance[name]}
             for name, data in sorted(payload.items())]
    manifest = {'schema': 'pim-handoff-manifest-v1', 'as_of': checkpoint['time'],
                'source_git_head': SOURCE_HEAD, 'formal_cases': 84, 'gates': 2,
                'payload_files': len(files), 'payload_bytes': total,
                'excluded': ['weights', 'traces', 'binaries', 'keys', 'resource history JSONL',
                             'unrelated uncommitted source', 'PUBLICATION.json (later external receipt)'],
                'hash_coverage': 'All payload files listed below; SHA256SUMS also covers MANIFEST.json. '
                                 'ZIP, SHA256SUMS itself, VERIFY.json and external publication receipts are not payload.',
                'files': files}
    write_json(OUT / 'MANIFEST.json', manifest)
    checksums = ''.join(f"{f['sha256']}  {f['path']}\n" for f in files)
    checksums += sha(read_small(OUT / 'MANIFEST.json')) + '  MANIFEST.json\n'
    (OUT / 'SHA256SUMS.txt').write_text(checksums, encoding='utf-8')
    # Retain a readable local package. Only these new destinations are written.
    for name, data in payload.items():
        if name.startswith('package/'):
            destination = OUT / name
            assert not destination.exists(), destination
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
    archive = OUT / ZIP_NAME
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, data in sorted(payload.items()):
            z.writestr(name, data)
        z.write(OUT / 'MANIFEST.json', 'MANIFEST.json')
        z.write(OUT / 'SHA256SUMS.txt', 'SHA256SUMS.txt')
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert set(z.namelist()) == set(payload) | {'MANIFEST.json', 'SHA256SUMS.txt'}
        for f in files:
            data = z.read(f['path'])
            assert len(data) == f['bytes'] and sha(data) == f['sha256'], f['path']
        assert z.read('MANIFEST.json') == read_small(OUT / 'MANIFEST.json')
        assert z.read('SHA256SUMS.txt') == read_small(OUT / 'SHA256SUMS.txt')
    archive_sha = sha(archive.read_bytes())
    (OUT / 'ARCHIVE.sha256').write_text(archive_sha + '  ' + ZIP_NAME + '\n', encoding='ascii')
    verify = {'schema': 'pim-handoff-verification-v1', 'status': 'passed', 'as_of': checkpoint['time'],
              'archive': ZIP_NAME, 'archive_bytes': archive.stat().st_size, 'archive_sha256': archive_sha,
              'payload_files': len(files), 'zip_members': len(files) + 2, 'payload_bytes': total,
              'zip_crc_ok': True, 'all_payload_sha256_ok': True, 'case_source_hashes_ok': True,
              'verified_formal': 84, 'verified_gates': 2, 'verified_case_sources': verified,
              'server_experiment_changed': False, 'large_inputs_read': False,
              'publication_receipt_external': True}
    write_json(OUT / 'VERIFY.json', verify)
    print(json.dumps({k: v for k, v in verify.items() if k != 'verified_case_sources'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
