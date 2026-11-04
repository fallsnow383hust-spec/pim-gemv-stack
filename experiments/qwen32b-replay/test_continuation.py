"""Offline admission/semantic-preservation checks; never invoke SSH or replay input."""
import ast
import json
import unittest
from unittest import mock

import continuation_contract as c
import prepare_continuation as p


def sample():
    jobs = json.loads((p.OLD_OUT / 'jobs.json').read_text())
    cases = {j['name']: dict(exists=False, result=None, producer=None) for j in jobs}
    for j in jobs[:7]:
        cases[j['name']] = dict(exists=True,
                               result=dict(status='validated', job=j, simulator_returncode=0),
                               producer=dict(status='complete'))
    row = dict(at=c.OLD_END + .1, available=40*c.GIB, disk_free=40*c.GIB, swap=0)
    return dict(at=c.OLD_END+2, unit=dict(ActiveState='inactive', MainPID='0'),
                processes=[], cgroup_pids=[], listeners=[], host_available=40*c.GIB,
                disk_free=40*c.GIB, last_resource=row, gate=dict(status='passed'),
                build=dict(experiment=c.BINARY_SHA), validator_sha256=c.VALIDATOR_SHA,
                jobs=jobs, cases=cases, active=None,
                completed=dict(jobs=[j['name'] for j in jobs[:7]]), failure=None,
                guard_failure=dict(at=c.OLD_END+.1,
                                   error='RuntimeError: deadline/host-available/swap/disk guard: '+json.dumps(row)+'\n'),
                journal=[])


def function_ast(text, name):
    return ast.dump(next(n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name==name))


class Admission(unittest.TestCase):
    def setUp(self):
        self.s = sample()
        self.now = c.OLD_END + 3

    def accept(self):
        return c.select_remaining(self.s, self.now)

    def reject(self):
        with self.assertRaises(AssertionError): self.accept()

    def test_only_unvalidated_jobs_selected_exactly(self):
        result = self.accept()
        self.assertEqual(result['remaining'], self.s['jobs'][7:])
        self.assertTrue(set(result['completed']).isdisjoint(j['name'] for j in result['remaining']))

    def test_validated_result_excluded_even_if_completed_receipt_lags(self):
        self.s['completed']['jobs'] = []
        self.assertEqual(len(self.accept()['remaining']), 7)

    def test_before_old_deadline_and_at_final_deadline_rejected(self):
        for now in (c.OLD_END-1, c.END):
            self.now = now
            self.reject()

    def test_stale_or_future_observation_rejected(self):
        for stamp in (self.now-61, self.now+1):
            self.s['at'] = stamp
            self.reject()

    def test_fresh_live_receipt_uses_checking_host_clock(self):
        self.s['at'] = self.now + .31251
        self.assertEqual(len(c.select_remaining(self.s, self.now, observed_at=self.now)['remaining']), 7)
        self.reject()  # Same-host snapshots still reject a future timestamp.

    def test_local_receipt_cannot_be_stale_or_future(self):
        for stamp in (self.now-61, self.now+1):
            with self.assertRaises(AssertionError):
                c.select_remaining(self.s, self.now, observed_at=stamp)

    def test_local_receipt_does_not_extend_absolute_run_window(self):
        for now in (c.OLD_END-1, c.END):
            with self.assertRaises(AssertionError):
                c.select_remaining(self.s, now, observed_at=now)

    def test_live_original_process_service_cgroup_or_port_rejected(self):
        for key, value in [('processes',[{'pid':1}]),('cgroup_pids',['1']),('listeners',[c.PORT])]:
            self.s = sample(); self.s[key] = value; self.reject()
        self.s = sample(); self.s['unit']['ActiveState'] = 'active'; self.reject()
        self.s = sample(); self.s['unit']['MainPID'] = '99'; self.reject()

    def test_low_host_memory_or_disk_rejected(self):
        for key in ('host_available','disk_free'):
            self.s = sample(); self.s[key] = 32*c.GIB-1; self.reject()

    def test_swap_and_original_resource_stop_rejected(self):
        for key, value in [('swap',1),('available',31*c.GIB),('disk_free',31*c.GIB)]:
            self.s = sample(); self.s['last_resource'][key] = value; self.reject()

    def test_no_timing_only_inference(self):
        self.s['guard_failure'] = None
        self.s['failure'] = dict(at=c.OLD_END+1,error='network EOF')
        self.reject()

    def test_explicit_systemd_timeout_can_replace_guard_receipt(self):
        self.s['guard_failure'] = None
        self.s['journal'] = [dict(__REALTIME_TIMESTAMP=str(int(c.OLD_END*1e6)),UNIT=c.OLD_UNIT,
                                 MESSAGE=c.OLD_UNIT+': Service reached runtime time limit. Stopping.')]
        self.assertEqual(len(self.accept()['remaining']),7)

    def test_unrelated_or_old_journal_not_a_deadline_proof(self):
        self.s['guard_failure'] = None
        self.s['journal'] = [dict(__REALTIME_TIMESTAMP=str(int(c.OLD_END*1e6)),UNIT='another.service',
                                 MESSAGE='Service reached runtime time limit.')]
        self.reject()

    def test_systemd_manager_identity_is_distinct_from_target_invocation(self):
        self.s['guard_failure'] = None
        self.s['journal'] = [dict(__REALTIME_TIMESTAMP=str(int(c.OLD_END*1e6)),UNIT=c.OLD_UNIT,
                                 _SYSTEMD_UNIT='init.scope',_SYSTEMD_INVOCATION_ID='manager-identity',
                                 INVOCATION_ID=c.OLD_INVOCATION,
                                 MESSAGE='Service reached runtime time limit.')]
        self.assertEqual(len(self.accept()['remaining']),7)

    def test_prior_nondeadline_failure_rejected(self):
        self.s['failure'] = dict(at=c.OLD_END-20,error='socket failure')
        self.reject()

    def test_changed_original_service_identity_rejected(self):
        self.s['unit']['InvocationID'] = 'different-invocation'
        self.reject()

    def test_validated_requires_matching_frozen_job_producer_and_exit(self):
        first = self.s['jobs'][0]['name']
        for key,value in [('job',{'name':first}),('simulator_returncode',1)]:
            self.s = sample();self.s['cases'][first]['result'][key] = value;self.reject()
        self.s = sample();self.s['cases'][first]['producer']['status'] = 'partial';self.reject()

    def test_deadline_partial_retained_and_only_then_selected(self):
        job = self.s['jobs'][7];case = self.s['cases'][job['name']]
        case.update(exists=True,result=dict(status='failed',job=job,ended_utc=c.OLD_END+.1,
                                            error="RuntimeError('feed/guard failed: []')"))
        self.s['active'] = dict(last_job=job['name'])
        self.assertIn(job, self.accept()['remaining'])
        case['result']['ended_utc'] = c.OLD_END-10;self.reject()

    def test_unexplained_partial_rejected(self):
        self.s['cases'][self.s['jobs'][8]['name']]['exists'] = True
        self.reject()

    def test_no_remaining_prohibits_continuation(self):
        for j in self.s['jobs']:
            self.s['cases'][j['name']] = dict(exists=True,result=dict(status='validated',job=j,
                    simulator_returncode=0),producer=dict(status='complete'))
        self.reject()

    def test_binary_or_validator_change_rejected(self):
        self.s['build']['experiment'] = 'changed';self.reject()
        self.s = sample();self.s['validator_sha256'] = 'changed';self.reject()


class Render(unittest.TestCase):
    def test_core_run_job_unchanged_and_existing_sources_untouched(self):
        original = (p.SOURCE/'controller.py').read_text()
        scripts = p.render()
        self.assertEqual(function_ast(original,'run_job'), function_ast(scripts['controller.py'].decode(),'run_job'))
        self.assertEqual(original,(p.SOURCE/'controller.py').read_text())
        self.assertNotIn(b'transport-gate',scripts['controller.py'])
        self.assertNotIn(b"job='transport-gate'",scripts['wait_service.py'])
        for name in ('controller.py','send.py','start_service.py'):
            self.assertIn(b'1793797200',scripts[name]);self.assertNotIn(b'1793784720',scripts[name])

    def test_sender_algorithm_only_new_port_and_deadline_label(self):
        expected = (p.SOURCE/'send.py').read_text().replace('17736','17737').replace("'original deadline'","'authorized final deadline'")
        self.assertEqual(function_ast(expected,'send'),function_ast(p.render()['send.py'].decode(),'send'))
        self.assertEqual(function_ast(expected,'candidates'),function_ast(p.render()['send.py'].decode(),'candidates'))

    def test_service_resource_properties_preserved(self):
        text = p.render()['start_service.py'].decode()
        for value in ('MemoryHigh=infinity','MemoryMax=infinity','MemorySwapMax=0','LimitAS=137438953472',
                      'CPUAffinity=2 6','KillMode=control-group','RuntimeMaxSec=','NoNewPrivileges=yes'):
            self.assertIn(value,text)
        self.assertIn(c.NEW_UNIT,text)

    def test_before_deadline_prepare_does_not_probe_or_write(self):
        with mock.patch.object(p.time,'time',return_value=c.OLD_END-1), mock.patch.object(p,'server_probe') as probe:
            with self.assertRaises(AssertionError):p.prepare()
            probe.assert_not_called()
        self.assertFalse(p.OUT.exists())


if __name__=='__main__':
    unittest.main()
