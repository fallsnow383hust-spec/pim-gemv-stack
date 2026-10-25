"""Create eight matched bounded-backend configs. Does not launch any run."""
import argparse
import json
from pathlib import Path

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('output', type=Path)
    p.add_argument('--groups', type=int, choices=(1,2,4), default=2)
    p.add_argument('--compute-cycles', type=int, default=96)
    p.add_argument('--data-cycles', type=int, default=0)
    p.add_argument('--manifest-in', required=True)
    a = p.parse_args()
    if a.compute_cycles <= 0 or a.data_cycles < 0: p.error('invalid service times')
    source = Path(__file__).resolve().parents[1] / 'configs/stage532-singlebase'
    a.output.mkdir(parents=True, exist_ok=False)
    for path in sorted(source.glob('*.json')):
        j = json.loads(path.read_text(encoding='utf-8'))
        j['schema'] = 'stage533-bounded-pim-v1'
        j['description'] = 'Finite abstract PIM service; no new formal experiment started'
        j['assumptions']['pim_data'] = ('Fixed data preparation plus fixed compute; no explicit PIM matrix/vector data traffic, '
            'row-buffer state, vector-reuse cache, or PIM-data/PTE shared contention. data_cycles=0 is ideal supply, not measured hardware.')
        j['assumptions']['pim_return'] = 'Independent abstract lanes; 128 bytes per 10 CPU cycles per lane. Does not reconfigure DDR or share its CPU/PTE bus.'
        j['assumptions']['pim_compute'] = (f'{a.compute_cycles} cycles at 2 GHz = {a.compute_cycles/2:g} ns; '
            '96 cycles is the reference assumption from 8 PUs x 4 sequential column dots, borrowing FP16 timing for BF16/FP32. Other values are sensitivity settings.')
        j['assumptions']['pim_merge'] = 'CPU-side abstract dual-ZMM merge: 4-cycle latency, one instruction per cycle. Modeling assumption, not measured CPU instruction timing.'
        j['assumptions']['pim_route'] = 'Matrix base PA decoded with native DRAM mapping; fixed channel/bankgroup group. Full data placement/gather is abstracted.'
        j['pim']['execution_model'] = 'bounded_v1'
        for key in ('latency','initiation_interval','engines'): del j['pim'][key]
        j['pim']['bounded_backend'] = dict(groups=a.groups,queue_per_group=16,result_slots_per_group=2,admission_interval=1,
            data_cycles=a.data_cycles,compute_cycles=a.compute_cycles,return_lanes=2,result_bytes=128,return_beat_bytes=128,
            return_beat_cycles=10,merge_cycles=4,merge_interval=1)
        j['physical_layout'] = dict(policy='champsim',seed=None,manifest_in=a.manifest_in)
        (a.output/path.name).write_text(json.dumps(j,indent=2)+'\n',encoding='utf-8')

if __name__ == '__main__': main()
