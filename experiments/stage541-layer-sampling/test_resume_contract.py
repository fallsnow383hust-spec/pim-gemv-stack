import copy
import json
from pathlib import Path
import unittest
from resume_contract import remaining_jobs, remaining_budget, schedule

REPORT = Path(__file__).resolve().parents[2] / 'reports/stage541-layer-sampling'


class ResumeContractTests(unittest.TestCase):
    def setUp(self):
        self.settings = {m:json.loads((REPORT/(m+'-settings.json')).read_text())
                         for m in ('smollm17','qwen7b')}
        self.state = json.loads((REPORT/'milestones/resume-prior-state-20261101.json').read_text())
        self.existing = [x['label'] for x in self.state['completed']]

    def test_exact_unrun_suffix(self):
        pending = remaining_jobs(self.settings,self.state,self.existing)
        self.assertEqual(len(pending),48)
        self.assertEqual(pending[0],'qwen7b-layer-001-w1-baseline')
        self.assertEqual(pending[-1],'qwen7b-head_tail-w4-pc_role_stride')
        self.assertFalse(set(pending)&set(self.existing))

    def test_unvalidated_directory_must_not_be_retried(self):
        with self.assertRaises(ValueError):
            remaining_jobs(self.settings,self.state,self.existing+['qwen7b-layer-001-w1-baseline'])

    def test_changed_or_duplicate_completion_rejected(self):
        for index in (0,73):
            state=copy.deepcopy(self.state)
            state['completed'][index]['label']='smollm17-full-baseline'
            with self.assertRaises(ValueError):remaining_jobs(self.settings,state,self.existing)

    def test_no_fresh_time_budget(self):
        budget=remaining_budget(self.state)
        self.assertEqual(budget['prior_attempt_seconds'],89896)
        self.assertEqual(budget['remaining_seconds'],169304)
        self.assertEqual(budget['prior_attempt_seconds']+budget['remaining_seconds'],72*3600)

    def test_other_failure_cannot_automatically_resume(self):
        self.state['error']="RuntimeError('case validation failed')"
        with self.assertRaises(ValueError):remaining_jobs(self.settings,self.state,self.existing)


if __name__=='__main__':unittest.main()
