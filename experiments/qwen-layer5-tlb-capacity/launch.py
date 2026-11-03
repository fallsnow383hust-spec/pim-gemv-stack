"""Use the existing guarded SSH transport and only the four small cached windows."""
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CLASSICS = HERE.parent/'qwen-layer5-classics'
sys.path.insert(0, str(CLASSICS))
import replay

REPORT = REPO/'reports/qwen-layer5-tlb-capacity'
RAW = REPORT/'raw'
WINDOWS = ('q7_early','q7_mid','s17_early','s17_mid')


def main():
    RAW.mkdir(exist_ok=True, parents=True)
    files = [HERE/'run.py', CLASSICS/'ledger.py', REPORT/'PLAN.md', replay.BASE/'jobs.py',
             replay.BASE/'build.py', replay.BASE/'walk_delta.h',
             REPO/'experiments/stage541-layer-sampling/validate_case.py',
             REPO/'reports/stage541-layer-sampling/evidence/runner.cc',
             REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg']
    setup = replay.PRIOR/'setup'
    files.extend(setup/name for name in ('manifest.json','qwen7b-config.json','smollm17-config.json'))
    baselines = {w:replay.read(replay.PRIOR/'runs'/f'{w}-4-off/receipt.json')['measurement_sha256'] for w in WINDOWS}
    proof = dict(files={p.name:replay.sha(p) for p in files},baselines=baselines)
    expected = RAW/'expected.json'
    expected.write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
    manifest = replay.read(setup/'manifest.json')
    files.extend(setup/manifest['cases'][w]['file'] for w in WINDOWS)
    bundle = RAW/'inputs.tar'
    with tarfile.open(bundle,'w') as archive:
        for path in [*files,expected]:
            archive.add(path,arcname=path.name)
    replay.submit(bundle,RAW,'pim-tlb-capacity-20261103-v1')


if __name__ == '__main__':
    main()
