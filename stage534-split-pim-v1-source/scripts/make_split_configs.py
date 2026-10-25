"""Generate eight matched Stage534 configurations; never launch experiments."""
import argparse
import hashlib
import json
from pathlib import Path


def generate(output, manifest, groups=2, compute=96, interval=None, slots=1, data=0, return_cycles=10):
    interval = compute if interval is None else interval
    if groups not in (1, 2, 4) or min(compute, interval, slots, return_cycles) <= 0 or data < 0 or slots > 64:
        raise ValueError('invalid finite backend profile')
    source = Path(__file__).resolve().parents[1] / 'configs/stage534-singlebase'
    output.mkdir(parents=True, exist_ok=False)
    for path in sorted(source.glob('*.json')):
        j = json.loads(path.read_text(encoding='utf-8'))
        backend = j['pim']['bounded_backend']
        backend.update(groups=groups, compute_cycles=compute, compute_interval=interval,
                       compute_slots_per_group=slots, data_cycles=data, return_beat_cycles=return_cycles)
        j['physical_layout'] = dict(policy='champsim', seed=None, manifest_in=manifest)
        j['parameter_provenance'] = {
            'geometry': '32x32 BF16 input, FP32 output; project ISA contract',
            'compute_cycles': f'{compute}/2={compute/2:g}ns; reference 96 cycles is a declared sequential-column assumption, not measured instruction latency',
            'compute_interval': f'{interval} CPU cycles after data preparation; separate from compute latency; {slots} finite active slots per group',
            'groups': f'{groups} abstract groups assigned by fixed PA channel/bankgroup rule; project modeling choice',
            'return': f'128 B per {return_cycles} cycles per lane; 10-cycle reference derives from 25.6 GB/s payload bandwidth, excludes protocol traffic',
            'sensitivity': 'variations are hypotheses to test, not claimed measurements from external paper/code',
            'external_alignment': 'use a complete topology/profile to reproduce an external design; do not combine a single-bank column interval with an unrelated multi-PU geometry',
        }
        j['assumptions']['pim_compute'] = j['parameter_provenance']['compute_cycles']
        j['assumptions']['pim_compute_profile'] = j['parameter_provenance']['compute_interval']
        j['assumptions']['pim_return'] = j['parameter_provenance']['return'] + '; independent abstract lanes, no CPU/PTE shared DQ traffic'
        j['backend_profile_sha256'] = hashlib.sha256(json.dumps(backend, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        (output/path.name).write_text(json.dumps(j, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('output', type=Path)
    p.add_argument('--manifest-in', required=True)
    p.add_argument('--groups', type=int, default=2)
    p.add_argument('--compute-cycles', type=int, default=96)
    p.add_argument('--compute-interval', type=int)
    p.add_argument('--compute-slots', type=int, default=1)
    p.add_argument('--data-cycles', type=int, default=0)
    p.add_argument('--return-cycles', type=int, default=10)
    a = p.parse_args()
    generate(a.output, a.manifest_in, a.groups, a.compute_cycles, a.compute_interval,
             a.compute_slots, a.data_cycles, a.return_cycles)
