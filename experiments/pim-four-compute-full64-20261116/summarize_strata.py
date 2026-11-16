"""Summarize accepted sample windows; enable each token estimate only after all seven windows."""
import argparse
import json
from pathlib import Path


def summarize(contract, campaign):
    units = contract['sampling']
    weights = {u['name']: u['expansion_factor'] for u in units}
    accepted = {name: row['metrics'] for name, row in campaign['accepted'].items()}
    if len({m['layout_sha256'] for m in accepted.values()}) > 1:
        raise ValueError('inconsistent physical layout')
    result = dict(accepted=len(accepted),planned=len(contract['inputs']),windows={},token_estimates={},
                  four_vs_one_warmup_cycle_change_pct={})
    for name, m in accepted.items():
        spec = contract['inputs'][name]
        if (m['measured_instructions'] != spec['end']-spec['begin']
                or m['measured_pim'] != spec['counts']['measured_pim']):
            raise ValueError('mismatched measured population: '+name)
        hist = m['computing_cycles']
        result['windows'][name] = dict(cycles=m['measured_cycles'],walks=m['walks'],
            measured_pim=m['measured_pim'],four_computing_cycle_fraction=hist.get('4',0)/sum(hist.values()))
    for warm in (1, 4):
        selected = {u:accepted[f'{u}-warm{warm}'] for u in weights if f'{u}-warm{warm}' in accepted}
        if len(selected) != len(units):
            continue
        def estimate(key):
            return sum(weights[u]*m[key] for u,m in selected.items())
        full = contract['full_token']
        if estimate('measured_instructions') != full['instructions'] or estimate('measured_pim') != full['expected_pim']:
            raise ValueError('sample weights do not reproduce captured full-token counts')
        num = sum(weights[u]*m['computing_cycles'].get('4',0) for u,m in selected.items())
        den = sum(weights[u]*sum(m['computing_cycles'].values()) for u,m in selected.items())
        result['token_estimates'][f'warm{warm}'] = dict(estimated_cycles=estimate('measured_cycles'),
            estimated_walks=estimate('walks'),estimated_four_computing_cycle_fraction=num/den)
    for unit in weights:
        a, b = (accepted.get(f'{unit}-warm{warm}') for warm in (1, 4))
        if a and b:
            result['four_vs_one_warmup_cycle_change_pct'][unit] = 100*(b['measured_cycles']/a['measured_cycles']-1)
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('contract', type=Path)
    p.add_argument('campaign', type=Path)
    args = p.parse_args()
    print(json.dumps(summarize(json.loads(args.contract.read_bytes()),json.loads(args.campaign.read_bytes())),indent=2))
