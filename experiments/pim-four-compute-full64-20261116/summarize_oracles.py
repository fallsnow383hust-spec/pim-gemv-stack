"""Calculate paired Oracle speedups and publish a token estimate only for complete seven-window sets."""
import argparse
import json
from pathlib import Path


def summarize(contract, baseline, lanes):
    weights = {unit['name']+'-warm1': int(unit['expansion_factor']) for unit in contract['sampling']}
    controls = {key: baseline['accepted'][key]['metrics'] for key in weights}
    results = {}
    planned = set()
    failures = {}
    for lane in lanes:
        for key in lane['order']:
            window, variant = key.split('/')
            if key in planned or window not in weights:
                raise ValueError('duplicate or unknown planned window: '+key)
            planned.add(key)
            results.setdefault(variant, {})
        for key, record in lane['accepted'].items():
            window, variant = key.split('/')
            if key not in lane['order'] or window in results[variant]:
                raise ValueError('duplicate or unplanned result: '+key)
            metrics = record['metrics']
            ref = controls[window]
            if (record['baseline_digest'] != ref['output_sha256'] or metrics['baseline_cycles'] != ref['measured_cycles']
                    or metrics['cycles'] <= 0 or record['runtime']['exit_code'] != 0):
                raise ValueError('result does not match the accepted control: '+key)
            cycles = metrics['cycles']
            base = ref['measured_cycles']
            results[variant][window] = dict(cycles=cycles, baseline_cycles=base, speedup=base/cycles,
                                            cycle_reduction_pct=100*(base-cycles)/base, walks=metrics['walks'],
                                            releases=metrics['releases'], digest=metrics['digest'])
        failures.update(lane['failed'])
    token = {}
    for name, windows in results.items():
        if set(windows) == set(weights):
            measured = sum(weights[k]*v['cycles'] for k,v in windows.items())
            base = sum(weights[k]*v['baseline_cycles'] for k,v in windows.items())
            token[name] = dict(estimated_cycles=measured, baseline_estimated_cycles=base, speedup=base/measured,
                               cycle_reduction_pct=100*(base-measured)/base)
    return dict(planned=len(planned),accepted=sum(len(rows) for rows in results.values()),failed=list(failures),
                windows=results,token_estimates=token)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('contract',type=Path)
    parser.add_argument('baseline',type=Path)
    parser.add_argument('lanes',type=Path,nargs='+')
    args=parser.parse_args()
    def load(path):
        return json.loads(path.read_bytes())
    print(json.dumps(summarize(load(args.contract),load(args.baseline),[load(path) for path in args.lanes]),indent=2))
