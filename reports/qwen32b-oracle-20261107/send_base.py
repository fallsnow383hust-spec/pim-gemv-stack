"""Windows streaming sender: existing checked chunks -> compressed pipe; no extra trace."""
import ctypes,gzip,hashlib,io,json,os,struct,subprocess,sys,time,zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/qwen32b-replay-20261104'
from stream_native import Normalizer,make_header,SEQ
from receive_stream import ChunkReader
END=1793784720.0
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3']
SERVER='/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-v1'
def save(p,x):
    t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8');t.replace(p)
def check_parts(settings):
    for p in settings['local_parts']:
        s=Path(p['path']).stat();assert s.st_size==p['size'] and s.st_mtime_ns==p['mtime_ns'],'accepted input changed'
def candidates(stream,warm,end):
    pending=b''
    while True:
        block=stream.read(4*1024*1024)
        if not block:break
        block=pending+block;pos=block.rfind(b'\n');assert pos>=0
        pending=block[pos+1:];block=block[:pos+1]
        at=block.rfind(b'"seq":');assert at>=0
        last=int(SEQ.match(block,at)[1])
        if last<warm:continue
        for raw in block.splitlines(keepends=True):
            if b'"event":"SAMPLE_SEGMENT"' in raw:continue
            m=SEQ.search(raw);assert m is not None
            seq=int(m[1])
            if seq<warm:continue
            if seq>end:return
            yield seq,raw
            if seq==end:return
    assert not pending,'partial input line'
