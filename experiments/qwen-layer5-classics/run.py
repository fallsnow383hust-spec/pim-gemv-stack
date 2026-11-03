"""Bounded short-window replay. Run from the isolated tmpfs beside the frozen runner."""
import hashlib
import json
from pathlib import Path

import build
import jobs

ROOT = Path(__file__).resolve().parent
POLICIES = ('pc_stride', 'markov_top1', 'ghb_pcdc')


def integrate(source):
    recognized = '(policy == "markov_top1" || policy == "ghb_pcdc")'
    source = build.replace_once(source, 'if (!(policy == "walk_delta"', 'if (!' + recognized + ' && !(policy == "walk_delta"')
    anchor = '  const u64 vpn = r.va >> 12;\n  if (prefetch_.policy == "next_page")'
    hook = '''  const u64 vpn = r.va >> 12;
  if (prefetch_.policy == "markov_top1" || prefetch_.policy == "ghb_pcdc") {
    static thread_local classic::Predictor classic_predictor;
    const auto prediction = classic_predictor.observe(prefetch_.policy == "markov_top1",
        r.asid, r.pc, vpn, r.instruction);
    if (prediction) candidate(r, *prediction << 12);
    return;
  }
  if (prefetch_.policy == "next_page")'''
    return '#include "classic.h"\n' + build.replace_once(source, anchor, hook)


def main():
    def file_sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    expected = jobs.read(ROOT / 'expected.json')
    for name, sha in expected['files'].items():
        assert file_sha(ROOT / name) == sha, name
    manifest = jobs.read(ROOT / 'manifest.json')
    for name in jobs.WINDOWS:
        spec = manifest['cases'][name]
        assert file_sha(ROOT / spec['file']) == spec['sha256']
    jobs.snapshot()
    build.build(integrate)
    jobs.snapshot()
    jobs.POLICIES.update({name: (name, 1) for name in POLICIES})
    for policy in ('off', 'next1'):
        gate = jobs.run_case(manifest, 'q7_early', 16, policy)
        assert gate['measurement_sha256'] == expected['gates'][policy]
    for name in jobs.WINDOWS:
        for slots in jobs.SLOTS:
            for policy in POLICIES:
                row = jobs.run_case(manifest, name, slots, policy)
                if name == 's17_mid':
                    assert row['cycles'] == expected['cpu'][str(slots)] and row['issued'] == 0
    jobs.save(ROOT / 'complete.json', {'new': 36, 'controls': 2, 'plan_sha256':file_sha(ROOT/'PLAN.md')})


if __name__ == '__main__':
    main()
