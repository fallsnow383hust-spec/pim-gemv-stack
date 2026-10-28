"""Add the bounded generated source to this new pilot; retain first gate evidence."""
import hashlib
import json
from pathlib import Path
import shutil
from prepare_source import transform_runner
from guard import run,write_json,stamp
root=Path(__file__).resolve().parent
assert json.loads((root/'native-state.json').read_text())['status']=='passed'
path=root/'source/native/champsim_stage3/runner.cc'
expected=json.loads((root/'base-source.json').read_text())['native/champsim_stage3/runner.cc']
assert hashlib.sha256(path.read_bytes()).hexdigest()==expected
path.write_text(transform_runner(path.read_text()))
shutil.copy2(root/'stage537_parametric.inc',path.parent/'stage537_parametric.inc')
write_json(root/'source/source-manifest-r2.json',{'time':stamp(),'generated_hashes':{
    str(p.relative_to(root/'source')):hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted((root/'source/native').rglob('*')) if p.is_file()}})
for mode in ['release','asan']:
    run(root,mode+'-parametric-build',['taskset','-c','2,3','cmake','--build',str(root/mode),'-j','1'],900)
    run(root,mode+'-parametric-ctest',['ctest','--test-dir',str(root/mode),'--output-on-failure'],180,sanitizer=(mode=='asan'))
write_json(root/'parametric-build-gate.json',{'time':stamp(),'status':'passed'})
