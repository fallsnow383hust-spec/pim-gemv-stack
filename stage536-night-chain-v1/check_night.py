"""Check that night continuation cannot silently broaden the approved plan."""
import copy
from pathlib import Path
import tempfile
import unittest
from controller import BASE,TASK_DIRECTORIES,task_bytes,validate_limits

class NightTests(unittest.TestCase):
    def setUp(self):
        self.m={'models':{'qwen25-7b':{},'qwen25-14b':{}},
            'prerequisite':str(BASE/'stage536-smollm17-pilot-v1'),
            'budget':{'approved':True,'limits':{'new_storage_gib':44,'aggregate_rss_gib':40,
                'max_replay_concurrency':6,'cumulative_storage_gib':85,'native_file_gib':12,
                'mixed_file_gib':24,'per_case_hours':12,'capture_hours':3,'conversion_hours':6,
                'campaign_hours':72,'disk_reserve_gib':80,'mem_available_reserve_gib':16,'process_swap_bytes':0}}}

    def test_accept_exact_approved_plan(self):
        validate_limits(self.m)

    def test_reject_unapproved_plan_and_missing_prerequisite(self):
        m=copy.deepcopy(self.m);m['budget']['approved']=False
        with self.assertRaises(RuntimeError):validate_limits(m)
        m=copy.deepcopy(self.m);m['prerequisite']=None
        with self.assertRaises(RuntimeError):validate_limits(m)
        m=copy.deepcopy(self.m);m['models']['another-model']={}
        with self.assertRaises(RuntimeError):validate_limits(m)

    def test_reject_each_resource_expansion(self):
        for name,value in self.m['budget']['limits'].items():
            m=copy.deepcopy(self.m)
            m['budget']['limits'][name]=value-1 if name in ('disk_reserve_gib','mem_available_reserve_gib') else value+1
            with self.subTest(name=name),self.assertRaises(RuntimeError):validate_limits(m)

    def test_count_both_controllers_and_code_but_not_existing_models(self):
        parent=Path(__file__).resolve().parent/'.test-tmp'
        parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as d:
            assert Path(d).resolve().is_relative_to(parent.resolve())
            root=Path(d);expected=0
            for i,name in enumerate(TASK_DIRECTORIES,1):
                (root/name).mkdir();(root/name/'evidence').write_bytes(b'x'*i);expected+=i
            (root/'old-models').mkdir();(root/'old-models/weights').write_bytes(b'not counted')
            self.assertEqual(task_bytes(root),expected)

if __name__=='__main__':unittest.main(verbosity=2)
