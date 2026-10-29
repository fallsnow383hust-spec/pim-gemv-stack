import copy
import json
from pathlib import Path
import unittest
from input_contract import fingerprint,packed
from stream_native import make_header

REPORT=Path(__file__).resolve().parents[2]/'reports/stage541-layer-sampling'


class InputIdentityTests(unittest.TestCase):
    def setUp(self):
        self.settings=json.loads((REPORT/'smollm17-settings.json').read_text())
        self.base=json.loads((REPORT/'evidence/runs/smollm17-full-baseline/producer.json').read_text())

    def test_actual_completed_pair_differs_only_in_header_path_length(self):
        oracle=json.loads((REPORT/'evidence/runs/smollm17-full-pim_l1/producer.json').read_text())
        self.assertNotEqual(self.base['normalized_plain_sha256'],oracle['normalized_plain_sha256'])
        self.assertEqual(fingerprint(self.settings,self.base),fingerprint(self.settings,oracle))
        self.assertEqual(self.base['plain_bytes']-oracle['plain_bytes'],2)

    def test_semantic_changes_are_not_ignored(self):
        original=fingerprint(self.settings,self.base)[0]
        for key in ('begin','end','warmup_begin','expected_pim'):
            changed=copy.deepcopy(self.base);changed['job'][key]+=1
            changed['plain_bytes']+=len(packed(make_header(self.settings,changed['job'])))-len(packed(make_header(self.settings,self.base['job'])))
            self.assertNotEqual(original,fingerprint(self.settings,changed)[0])
        changed=copy.deepcopy(self.settings)
        key=next(iter(changed['remap']));changed['remap'][key]+=1
        self.assertNotEqual(original,fingerprint(changed,self.base)[0])
        changed=copy.deepcopy(self.base);changed['source_identity']['inode']+=1
        with self.assertRaises(ValueError):fingerprint(self.settings,changed)


if __name__=='__main__':unittest.main(verbosity=2)
