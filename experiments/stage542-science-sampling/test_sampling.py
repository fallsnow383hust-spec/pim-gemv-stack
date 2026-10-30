"""Meaningful boundary, instruction preservation and invalid-input checks."""
import json
from pathlib import Path
import unittest
from policy import make_plan, jobs
from stream_mixed import relocate


class SamplingTests(unittest.TestCase):
    def test_all_real_contracts_cover_whole_roi(self):
        root=Path(__file__).resolve().parents[2]/'reports/latpc-science-full-pages-20261029/snapshots/20261030-0805/evidence/runs'
        for p in root.glob('*-full-baseline/input-contract.json'):
            c=json.loads(p.read_text());plan=make_plan(c)
            self.assertEqual(plan['selected_iterations_one_based'],[1,6,16,26,32])
            self.assertEqual(sum(u['represented_instructions'] for u in plan['units']),c['job']['end']-c['job']['begin'])
            self.assertEqual(plan['units'][0]['begin'],c['job']['begin'])
            self.assertEqual(plan['units'][-1]['end'],c['job']['end'])
            for u in plan['units']:
                self.assertLess(u['warmup_begin']['4'],u['warmup_begin']['1'])
                self.assertLess(u['warmup_begin']['1'],u['begin'])
            self.assertEqual(len(list(jobs({'contracts':{'capture':c},'plan':plan}))),11)

    def test_relocation_changes_only_position(self):
        original={'event':'PIM_OP','event_seq':543,'seq':543,'pc':123,'matrix_va':123456,'source_registers':[1,2],'memory_accesses':[{'va':11,'bytes':64}]}
        actual=json.loads(relocate((json.dumps(original)+'\n').encode(),543,500))
        self.assertEqual(actual,dict(original,event_seq=43))

    def test_reject_sequence_corruption(self):
        with self.assertRaises(ValueError):relocate(b'{"event_seq":4}\n',5,0)
        with self.assertRaises(ValueError):relocate(b'{"event_seq":5,"event_seq":5}\n',5,0)


if __name__=='__main__':unittest.main()
