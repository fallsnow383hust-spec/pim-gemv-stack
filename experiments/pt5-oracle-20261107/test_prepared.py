"""Checks using collected real small-gate outputs; no model inputs or server work."""
import copy
import ast
import importlib.util
import json
from pathlib import Path
import sys
import unittest

REPO=Path(__file__).resolve().parents[2]
OUT=REPO/'reports/pt5-oracle-20261107'
sys.path.insert(0,str(OUT))
from validate import validate
from runtime import config
import prepare_sources


class Prepared(unittest.TestCase):
    def setUp(self):
        self.settings=json.loads((OUT/'smollm17-settings.json').read_bytes())
        lines=[json.loads(s) for s in (OUT/'synthetic.jsonl').read_text().splitlines()]
        begin=lines[0]['measurement_begin_event_seq'];events=lines[2:]
        self.job=dict(model='synthetic',unit='fixture',warmup_layers=None,warmup_begin=0,begin=begin,end=len(events),expected_pim=sum(e['event']=='PIM_OP' for e in events[begin:]))
        self.settings.update(model='synthetic',page_count=64)
        self.gates=OUT/'gate-evidence/small-gates-new-layout'
    def test_reproducible_source_overlay(self):
        for rel,m in json.loads((OUT/'source-manifest.json').read_bytes()).items():
            original=(REPO/m['origin']).read_text(encoding='utf8')
            self.assertEqual(prepare_sources.transform(rel,original),(OUT/'source'/rel).read_text(encoding='utf8'),rel)
    def test_168_unique_paired_jobs_without_full_model(self):
        jobs=json.loads((OUT/'jobs.json').read_bytes())
        self.assertEqual(len(jobs),168);self.assertEqual(len({j['label'] for j in jobs}),168)
        groups={}
        for i in jobs:
            self.assertNotIn(i['job']['unit'],('entry','full'))
            key=(i['job']['model'],i['job']['unit'],i['job']['warmup_layers'])
            groups.setdefault(key,[]).append(i['mode'])
        self.assertEqual(len(groups),24)
        self.assertTrue(all(v==['baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc'] for v in groups.values()))
    def test_actual_five_level_gate_outputs(self):
        for mode in ['baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc']:
            validate(json.loads((self.gates/(mode+'.json')).read_bytes()),self.settings,self.job,mode)
    def test_old_four_level_output_rejected(self):
        with self.assertRaises(ValueError):validate(json.loads((self.gates/'old4.json').read_bytes()),self.settings,self.job,'baseline')
    def test_mismatched_new_layout_rejected(self):
        with self.assertRaises(ValueError):validate(json.loads((self.gates/'baseline.json').read_bytes()),self.settings,self.job,'baseline',dict(layout_sha256='wrong'))
    def test_missing_l5_statistics_rejected(self):
        o=json.loads((self.gates/'baseline.json').read_bytes());del o['summary']['measurement']['mmu']['psc']['all']['levels']['pml5']
        with self.assertRaises(ValueError):validate(o,self.settings,self.job,'baseline')
    def test_bad_retirement_rejected(self):
        o=json.loads((self.gates/'baseline.json').read_bytes());o['summary']['measurement']['retired']-=1
        with self.assertRaises(ValueError):validate(o,self.settings,self.job,'baseline')
    def test_header_excludes_only_receipt_path(self):
        spec=importlib.util.spec_from_file_location('pt5_stream',OUT/'stream_native.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        settings=json.loads((OUT/'smollm17-settings.json').read_bytes());job=json.loads((OUT/'jobs.json').read_bytes())[0]['job']
        self.assertEqual(mod.make_header(settings,dict(job,producer_result='/a')),mod.make_header(settings,dict(job,producer_result='/b')))
    def test_only_requested_oracle_changes(self):
        for mode in ['pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc']:
            c=config(self.settings,mode);original=self.settings['config']
            self.assertEqual(c['memory_hierarchy'],original['memory_hierarchy'])
            self.assertEqual(c['physical_layout'],{'policy':'champsim','seed':None})
            self.assertEqual(c['pim']['bounded_backend'],original['pim']['bounded_backend'])
    def test_embedded_remote_python_has_no_nul_and_compiles(self):
        checked=0
        for name in ('auth_entry.py','collector.py','owner.py'):
            tree=ast.parse((Path(__file__).parent/name).read_text(encoding='utf8'))
            for node in ast.walk(tree):
                if isinstance(node,ast.Constant) and isinstance(node.value,str) and node.value.startswith('import pathlib'):
                    self.assertNotIn(chr(0),node.value)
                    compile(node.value.replace('%r',repr('placeholder')),name+'-remote','exec');checked+=1
        self.assertGreaterEqual(checked,4)


if __name__=='__main__':unittest.main(verbosity=2)
