"""Verify exact single-variable definitions and unchanged observer sources."""
import ast
from pathlib import Path
import client
from audit import read, save, sha, config_mmu, config_json

def main():
    for p in client.HERE.glob('*.py'):
        ast.parse(p.read_text(encoding='utf8'))
    files, plan = client.prepare()
    assert plan['formal_cases'] == 2 and plan['modes'] == ['walker16']
    frozen = client.HERE.parent/'llm-translation-queues'
    sources = {n:sha(client.HERE/n) for n in ('observer.h','observer_test.cc','instrument.py')}
    for n, h in sources.items():
        assert h == sha(frozen/n), n
    for model in plan['models']:
        ref = read(client.REPORT/(model+'-reference.json'))
        before = dict(x.split() for x in ref['mmu'].splitlines())
        after = dict(x.split() for x in config_mmu(ref['mmu'],'walker16').splitlines())
        assert {k for k in before if before[k] != after[k]} == {'walkers'}
        assert (before['walkers'],after['walkers']) == ('4','16')
        assert before['l1_mshrs'] == before['stlb_mshrs'] == '4'
        assert config_json(ref['config'],'walker16') == ref['config']
    save(client.REPORT/'local-validation.json', dict(syntax=True, unchanged_observer_sources=sources,
         exact_config_diffs=2, only_change={'walkers':[4,16]}, historical_large_inputs_hashed=False))
    print('PASS: syntax, unchanged observers, exactly two walker-only configurations, input receipts')

if __name__ == '__main__':
    main()
