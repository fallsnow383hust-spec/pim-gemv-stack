"""Preserve first compile failure; repair JSON extraction overload ambiguity."""
import hashlib
import json
from pathlib import Path
import shutil
from guard import run,write_json,stamp
root=Path(__file__).resolve().parent
failure=(root/'runs/release-parametric-build/stdout.log').read_text()
assert 'operator>>' in failure
shutil.copy2(root/'stage537_parametric.inc',root/'source/native/champsim_stage3/stage537_parametric.inc')
write_json(root/'source/source-manifest-r3.json',{'time':stamp(),'generated_hashes':{
    str(p.relative_to(root/'source')):hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted((root/'source/native').rglob('*')) if p.is_file()}})
for mode in ['release','asan']:
    run(root,mode+'-parametric-build-r2',['taskset','-c','2,3','cmake','--build',str(root/mode),'-j','1'],900)
    run(root,mode+'-parametric-ctest-r2',['ctest','--test-dir',str(root/mode),'--output-on-failure'],180,sanitizer=(mode=='asan'))
write_json(root/'parametric-build-gate.json',{'time':stamp(),'status':'passed',
    'preserved_failure':'runs/release-parametric-build','fix':'json::parse avoids ambiguous ChampSim extent shift overload'})
