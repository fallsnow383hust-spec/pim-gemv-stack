"""Admission regression checks against saved small live receipts; no experiment."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import finalcase_contract as c
import prepare_finalcase as p


class FinalCaseAdmission(unittest.TestCase):
    def setUp(self):
        self.s = json.loads((p.OUT / 'prior-live-admission.json').read_text())['snapshot']
        self.now = c.START + 1200
        for v in self.s.values():
            v['at'] = self.now

    def choose(self, **kw):
        return c.select_remaining(self.s, now=self.now, **kw)

    def test_only_missing_case(self):
        chosen = self.choose()
        self.assertEqual(len(set(chosen['completed'])), 13)
        self.assertEqual([j['name'] for j in chosen['remaining']], ['head_tail-warm4'])

    def test_reject_unfinished_old_process(self):
        for section, key, value in [('original', 'processes', [{'pid': 7}]),
                                    ('continuation', 'cgroup_pids', ['7']),
                                    ('continuation', 'listeners', [17738]),
                                    ('continuation', 'host_available', 31*c.GIB),
                                    ('original', 'disk_free', 31*c.GIB)]:
            with self.subTest(key=key):
                before = self.s[section][key]; self.s[section][key] = value
                with self.assertRaises(AssertionError): self.choose()
                self.s[section][key] = before

    def test_unit_identity(self):
        for key, value in [('InvocationID', 'different'), ('MainPID', '42'), ('ActiveState', 'active')]:
            with self.subTest(key=key):
                old = self.s['continuation']['unit'][key]
                self.s['continuation']['unit'][key] = value
                with self.assertRaises(AssertionError): self.choose()
                self.s['continuation']['unit'][key] = old

    def test_nondeadline_and_swap_failure(self):
        old = copy.deepcopy(self.s)
        for mutate in [lambda: self.s['continuation'].update(guard_failure=None),
                       lambda: self.s['continuation']['last_resource'].update(swap=1),
                       lambda: self.s['continuation']['failure'].update(at=c.OLD_END-10),
                       lambda: self.s['continuation']['cases'][c.TARGET]['result'].update(error='unexpected crash')]:
            self.s = copy.deepcopy(old); mutate()
            with self.assertRaises(AssertionError): self.choose()

    def test_expired_and_stale(self):
        for now in [c.START-1, c.END, c.END+1]:
            with self.assertRaises(AssertionError): c.select_remaining(self.s, now=now)
        with self.assertRaises(AssertionError): self.choose(observed_at=self.now-61)
        with self.assertRaises(AssertionError): self.choose(observed_at=self.now+1)
        for v in self.s.values(): v['at'] = self.now+0.31
        self.assertEqual(len(self.choose(observed_at=self.now)['completed']), 13)

    def test_frozen_subset_and_runtime(self):
        self.s['continuation']['jobs'][-1]['warmup_begin'] += 1
        with self.assertRaises(AssertionError): self.choose()
        self.setUp(); self.s['continuation']['settings_sha256'] = 'changed'
        with self.assertRaises(AssertionError): self.choose()
        self.setUp(); self.s['continuation']['build']['experiment'] = 'changed'
        with self.assertRaises(AssertionError): self.choose()

    def test_never_repeat_validated_target(self):
        job = self.s['continuation']['jobs'][-1]
        self.s['continuation']['cases'][c.TARGET].update(
            result={'job': job, 'status': 'validated', 'simulator_returncode': 0},
            producer={'status': 'complete'})
        with self.assertRaises(AssertionError): self.choose()

    def test_render_only_changes_namespace_deadline(self):
        outputs = p.render()
        for name in ('controller.py', 'send.py', 'start_service.py', 'wait_service.py'):
            text = outputs[name].decode()
            for new, old in [(c.NEW_ROOT,c.OLD_ROOT), (c.NEW_UNIT,'pim-qwen32b-replay-cont1-20261104.service'),
                             (c.REPORT_NAME,c.OLD_REPORT), (str(c.END),'1793797200'),
                             (str(c.PORT),'17737'), ('2026-11-04 15:26:00 UTC','2026-11-04 13:00:00 UTC')]:
                text = text.replace(new, old)
            self.assertEqual(text, (p.OLD_OUT/name).read_text('utf-8'))

    def test_duplicate_sender_waiter_are_rejected(self):
        with tempfile.TemporaryDirectory(dir=p.ROOT / '.tmp', prefix='finalcase-test-') as directory:
            out = Path(directory)
            self.assertTrue(out.resolve().is_relative_to((p.ROOT / '.tmp').resolve()))
            with patch.object(c, 'validate_manifest'), patch.object(c.time, 'time', return_value=self.now), \
                 patch.object(c, 'windows_snapshot', return_value={'processes': []}), \
                 patch('sys.argv', ['wait_service.py']):
                c.local_admit(out)
                (out/'waiter.once').touch()
                with self.assertRaises(AssertionError): c.local_admit(out)
                (out/'waiter.once').unlink(); (out/'sender.once').touch()
                with self.assertRaises(AssertionError): c.local_admit(out)


if __name__ == '__main__':
    unittest.main(verbosity=2)
