"""Meaningful rejection tests for model shape/ROI/coverage and scoped budgets."""
import copy
import json
from pathlib import Path
import unittest
from audit import BASE
import campaign as c

class Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract=c.read(Path(__file__).with_name('contracts.json'))['smollm2-17b']
        cls.work=c.read(BASE/'stage536-reference-gate-v1/workload.json')
        cls.route=c.read(BASE/'stage536-reference-gate-v1/routing.json')

    def test_real_all_layer_reference(self):
        c.validate_reference(self.work,self.route,self.contract)

    def test_reject_window_input_and_precision_changes(self):
        for field,val in [('completed_decode_tokens',1),('warmup_decode_tokens',8),
                          ('measured_decode_tokens',8),('context_capacity',512),('threads',2),
                          ('kv_cache_type','f16'),('prompt_token_ids',[1]),('decode_input_token_ids',[1,2])]:
            with self.subTest(field=field):
                w=copy.deepcopy(self.work);w[field]=val
                with self.assertRaises(RuntimeError):c.validate_reference(w,self.route,self.contract)

    def test_reject_missing_layer_and_wrong_matrix_shape(self):
        for field in ('calls','outputs'):
            r=copy.deepcopy(self.route)
            row=next(x for x in r['records'] if x['route']=='pim_bf16_gemv' and x['phase']=='measured_decode')
            row[field]+=32
            with self.assertRaises(RuntimeError):c.validate_reference(self.work,r,self.contract)

    def test_capture_scales_each_model(self):
        for model,s in c.read(Path(__file__).with_name('contracts.json')).items():
            good=dict(decode_windows=2,pim_invocations=2*s['gemv_calls_per_decode'],pim_instructions=2*s['tiles_per_decode'])
            c.validate_capture(good,s)
            for key in good:
                bad={**good,key:good[key]-1}
                with self.assertRaises(RuntimeError):c.validate_capture(bad,s)

    def test_conversion_requires_native_producers_and_complete_roi(self):
        p=2*self.contract['tiles_per_decode']
        good=dict(native_pim_validation={'status':'passed'},pim_instructions=p,cpu_instructions=10,
                  total_instructions=p+10,decode_windows=[{'phase':'warmup'},{'phase':'measured'}],measurement_begin_event_seq=5)
        c.validate_conversion(good,self.contract)
        for key,value in [('native_pim_validation',{'status':'failed'}),('total_instructions',p),
                          ('pim_instructions',p-1),('measurement_begin_event_seq',0),('decode_windows',[{'phase':'measured'}])]:
            with self.assertRaises(RuntimeError):c.validate_conversion({**good,key:value},self.contract)

    def test_budget_does_not_smuggle_large_models_under_old_limits(self):
        b=c.limited_budget()['limits']
        self.assertEqual((b['aggregate_rss_gib'],b['disk_reserve_gib'],b['cumulative_storage_gib']),(12,115,55))
        with self.assertRaisesRegex(RuntimeError,'old-limit subset'):
            c.prepare(BASE/'stage536-test-not-created',['qwen25-14b'])
        self.assertFalse((BASE/'stage536-test-not-created').exists())

    def test_explicit_permission_flag(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix='stage536-test-') as td:
            f=Path(td)/'budget.json';f.write_text(json.dumps({'approved':False}))
            with self.assertRaisesRegex(RuntimeError,'approval'):
                c.prepare(BASE/'stage536-test-not-created',['qwen25-7b'],f)
        self.assertFalse((BASE/'stage536-test-not-created').exists())

if __name__=='__main__':unittest.main(verbosity=2)
