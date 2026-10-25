"""Use the preserved native converter; gzip-6 is the only output adaptation."""
import gzip, json, pathlib, sys
sys.dont_write_bytecode=True
BASE=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
sys.path.insert(0,str(BASE/'stage513-source-v1'))
from pimstack import native_pim_trace as converter
original=converter._open_cpu_text
def compressed(path,mode):
    if 'w' in mode and pathlib.Path(path).suffix.lower()=='.gz':
        return gzip.open(path,mode+'t',encoding='utf-8',newline='\n',compresslevel=6)
    return original(path,mode)
converter._open_cpu_text=compressed
root=pathlib.Path(sys.argv[1]).resolve()
assert root==BASE/'stage535-full28-w8-m8-v1/capture'
assert not (root/'mixed-v12.jsonl.gz').exists()
print(json.dumps(converter.write_mixed_trace(root/'native.jsonl.gz',root/'markers.jsonl',root/'mixed-v12.jsonl.gz'),indent=2))
