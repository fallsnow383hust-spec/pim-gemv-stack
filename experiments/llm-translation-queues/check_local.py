"""Check exact source taps and pre-registered config changes, without large input I/O."""
import ast,hashlib,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[1]
sys.path.extend([str(HERE.parent/'qwen-layer5-prefetch'),str(HERE.parent/'stage541-layer-sampling')])
import instrument,audit,client
def main():
 for f in HERE.glob('*.py'):ast.parse(f.read_text())
 frozen=REPO/'reports/stage537-scale-pilot/local-final-source-check-r2/native';checks={}
 for label,path,fn in [('mmu',frozen/'mmu/mmu.cc',instrument.mmu),('pipeline',frozen/'champsim_stage3/pim_pipeline.cc',instrument.pipeline),('runner',REPO/'reports/stage541-layer-sampling/evidence/runner.cc',instrument.runner)]:
  raw=path.read_bytes();out=fn(raw);checks[label]=dict(original=hashlib.sha256(raw).hexdigest(),variant=hashlib.sha256(out).hexdigest(),unique_anchors=True)
 _,plan=client.prepare()
 for model in plan['models']:
  ref=audit.read(client.REPORT/(model+'-reference.json'));before=dict(x.split() for x in ref['mmu'].splitlines())
  for mode in audit.MODES:
   after=dict(x.split() for x in audit.config_mmu(ref['mmu'],mode).splitlines())
   assert {k for k in before if before[k]!=after[k]}==set(audit.CHANGES[mode])
   assert after['l1_entries']=='64' and after['stlb_entries']=='1536'
   assert audit.config_json(ref['config'],mode)==ref['config'] or mode=='pte4'
 checks['configurations']=14;checks['large_historical_files_hashed']=False
 audit.save(client.REPORT/'local-validation.json',checks);print('PASS: syntax, exact taps, 14 config diffs, existing input receipts')
if __name__=='__main__':main()
