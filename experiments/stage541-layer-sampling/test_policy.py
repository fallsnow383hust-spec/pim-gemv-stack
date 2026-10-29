import gzip
import json
from pathlib import Path
import sys
import unittest
from policy import selected_strata,build_plan
from stream_native import Normalizer

REPO=Path(__file__).resolve().parents[2]
OLD=REPO/'reports/stage540-sampled-traces'
sys.path.insert(0,str(REPO/'experiments/stage540-sampled-traces'))
from normalize_samples import normalize_record

class SamplingTests(unittest.TestCase):
    def test_shared_layer_selection_and_partition(self):
        expected={24:[1,5,12,19,24],28:[1,5,14,23,28],64:[1,11,32,53,64],80:[1,14,40,66,80],126:[1,22,63,104,126]}
        for n,wanted in expected.items():
            s=selected_strata(n)
            self.assertEqual([x['selected_layer']+1 for x in s],wanted)
            self.assertEqual([i for x in s for i in range(x['begin_layer'],x['end_layer'])],list(range(n)))
    def test_complete_instruction_weight_and_warmup_history(self):
        for model,n in [('smollm17',24),('qwen7b',28)]:
            rows=[json.loads(s) for s in (OLD/'inputs'/f'{model}-markers.jsonl').read_text().splitlines()]
            p=build_plan(rows,n,model)
            self.assertEqual(sum(x['represented_instructions'] for x in p['units']),p['full']['instructions'])
            self.assertEqual(p['units'][0]['begin'],p['full']['begin'])
            self.assertEqual(p['units'][-1]['end'],p['full']['end'])
            self.assertAlmostEqual(sum(x['instruction_weight'] for x in p['units']),1)
            for u in p['units']:
                self.assertLess(u['warmup_begins']['4'],u['warmup_begins']['1'])
                self.assertLess(u['warmup_begins']['1'],u['begin'])
            self.assertLess(p['units'][1]['warmup_begins']['1'],p['full']['begin'])
    def test_fast_normalization_equals_existing_reference(self):
        for model in ('smollm17','qwen7b'):
            with gzip.open(OLD/'normalized'/f'{model}-v1/front_q.jsonl.gz','rt') as f:h=json.loads(next(f))
            remap={int(k):v for k,v in h['register_full_to_dense'].items()}
            norm=Normalizer(remap)
            with gzip.open(OLD/'runs'/f'{model}-v1/candidates.jsonl.gz','rt') as f:
                first=json.loads(next(f));begin=first['plan']['samples'][0]['warmup_begin']
                for i,line in enumerate(f):
                    if i==10000:break
                    raw=json.loads(line)['record'];seq=raw['seq']
                    actual=json.loads(norm.line(json.dumps(raw,separators=(',',':')).encode()+b'\n',seq,begin))
                    ref=normalize_record(raw,remap,begin,18,0)
                    for k in ('core_id','thread_id','origin'):ref.pop(k,None);actual.pop(k,None)
                    self.assertEqual(actual,ref)
    def test_refuse_corrupt_or_unmapped_records(self):
        n=Normalizer({1:1,2:2})
        r=dict(seq=0,event='CPU_INSTR',source_registers=[1],destination_registers=[2],address_source_registers=[])
        b=json.dumps(r,separators=(',',':')).encode()+b'\n'
        with self.assertRaises(ValueError):n.line(b,1,0)
        r['source_registers']=[99]
        with self.assertRaises(KeyError):n.line(json.dumps(r,separators=(',',':')).encode()+b'\n',0,0)
    def test_duplicate_address_source_dependency_preserved(self):
        n=Normalizer({1:11,2:12})
        r=dict(seq=3,event='CPU_INSTR',source_registers=[1,2],destination_registers=[],address_source_registers=[1])
        x=json.loads(n.line(json.dumps(r,separators=(',',':')).encode()+b'\n',3,2))
        self.assertEqual(x['source_registers'],[12]);self.assertEqual(x['address_source_registers'],[11])
        self.assertEqual(x['event_seq'],1)

if __name__=='__main__':unittest.main(verbosity=2)
