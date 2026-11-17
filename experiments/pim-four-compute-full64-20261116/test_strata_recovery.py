"""Exercise interrupted-window scheduling with small files and a stub simulator."""
from contextlib import ExitStack
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'champsim-tlb-oracles-20261116'))
import ram_workspace as ram
import strata_campaign as campaign


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.work = Path(stack.enter_context(TemporaryDirectory()))
        units = ['layer-001','head_tail']
        names = [f'{unit}-warm{n}' for n in (1,4) for unit in units]
        jobs = {name:dict(end=2,warmup_begin=0) for name in names}
        original = self.work/names[0]/'output.json'
        original.parent.mkdir()
        original.write_text('retained')
        ram.save(self.work/'campaign.json', dict(accepted={names[0]:dict(metrics={
            'layout_sha256':'layout','output_sha256':campaign.sha(original)})}))
        ram.save(self.work/'input-ready.json', dict(sha256='raw'))
        ram.save(self.work/'strata-contract.json', dict(raw=dict(sha256='raw'),
                 inputs={name:dict(sha256=name) for name in names}))
        frozen = Mock()
        frozen.stat.return_value = Mock(st_dev=27,st_ino=107287,st_size=595440594,st_mtime_ns=1794382031339209629)
        stack.enter_context(patch.multiple(campaign, WORK=self.work, UNITS=units, HASHES={}, CACHE=frozen,
            enter=lambda unit:self.work, reference_jobs=lambda:jobs,
            code_pages=lambda:[(1,i) for i in range(166)], available_memory=lambda:51*ram.GIB,
            inspect_case=lambda directory,job,layout:dict(layout_sha256=layout,
                                                         output_sha256=campaign.sha(directory/'output.json'))))
        stack.enter_context(patch.object(campaign.time,'monotonic',side_effect=count(100,100)))
        self.calls = []

    def simulate(self, argv, log, cg, **kwargs):
        name = log.parent.name
        self.calls.append(name)
        log.write_text('original attempt '+name)
        if len(self.calls)==1:
            raise ram.HostMemoryReserveReached(31*ram.GIB,51*ram.GIB)
        (log.parent/'output.json').write_text('complete')
        ram.save(log.parent/'input.json', dict(normalized_original_sha256=name))
        return dict(exit_code=0)

    def test_rotates_interrupted_window_and_preserves_evidence(self):
        with patch.object(campaign,'monitored',self.simulate):
            campaign.run()
        self.assertEqual(self.calls,['head_tail-warm1','layer-001-warm4','head_tail-warm4','head_tail-warm1'])
        self.assertEqual((self.work/'layer-001-warm1/output.json').read_text(),'retained')
        receipt=ram.read(self.work/'campaign.json')
        self.assertEqual((receipt['status'],len(receipt['accepted'])),('completed',4))
        r,=receipt['reserve_interruptions']
        self.assertEqual(r['available'],31*ram.GIB)
        self.assertEqual((self.work/r['archive']/'sim.log').read_text(),'original attempt head_tail-warm1')

    def test_other_failures_propagate(self):
        with patch.object(campaign,'monitored',side_effect=RuntimeError('job swap reached')) as runner:
            with self.assertRaisesRegex(RuntimeError,'job swap reached'):
                campaign.run()
        self.assertEqual(runner.call_count,1)
        self.assertFalse((self.work/'attempts').exists())

    def test_reserve_exception_records_measured_bytes_before_launch(self):
        with patch.object(ram,'available_memory',return_value=31*ram.GIB):
            with self.assertRaises(ram.HostMemoryReserveReached) as ctx:
                ram.monitored([], self.work/'no-process.log', self.work)
        self.assertEqual(ctx.exception.available,31*ram.GIB)
        self.assertFalse((self.work/'no-process.log').exists())


if __name__ == '__main__':
    unittest.main()
