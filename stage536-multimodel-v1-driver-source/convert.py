"""Use the frozen native converter with the established lossless gzip-6 setting."""
import gzip
import json
from pathlib import Path
import sys
from audit import BASE
sys.dont_write_bytecode=True
sys.path.insert(0,str(BASE/'stage513-source-v1'))
from pimstack import native_pim_trace as converter

original=converter._open_cpu_text
def output_stream(path,mode):
    if 'w' in mode and Path(path).suffix=='.gz':
        return gzip.open(path,mode+'t',encoding='utf-8',newline='\n',compresslevel=6)
    return original(path,mode)

if __name__=='__main__':
    root=Path(sys.argv[1]).resolve()
    assert root.parent.parent.parent==BASE and root.parent.parent.name.startswith('stage536-')
    assert root.name=='capture' and not (root/'mixed-v12.jsonl.gz').exists()
    converter._open_cpu_text=output_stream
    print(json.dumps(converter.write_mixed_trace(root/'native.jsonl.gz',root/'markers.jsonl',root/'mixed-v12.jsonl.gz'),indent=2))
