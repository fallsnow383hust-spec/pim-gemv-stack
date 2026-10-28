"""Repair only sanitizer startup after preserved RLIMIT_AS/shadow-VA failure."""
from pathlib import Path
import json
from guard import run,write_json,stamp
root=Path(__file__).resolve().parent
assert json.loads((root/'runs/release-ctest/result.json').read_text())['returncode']==0
assert 'ReserveShadowMemoryRange failed' in (root/'runs/asan-ctest/stdout.log').read_text()
run(root,'asan-ctest-r2',['ctest','--test-dir',str(root/'asan'),'--output-on-failure'],180,sanitizer=True)
write_json(root/'build-gate-r2.json',{'time':stamp(),'status':'passed',
    'release_result':'runs/release-ctest/result.json','asan_result':'runs/asan-ctest-r2/result.json',
    'preserved_failure':'runs/asan-ctest','fix':'Only ASan tests omit sparse virtual-address cap; RSS/swap/system/disk guards unchanged'})
