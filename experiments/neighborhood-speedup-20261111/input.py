"""Materialize only the authorized original ROI for reuse by the matched pair."""
import gzip, hashlib, io, json, os, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path[:0]=[str(ROOT/'experiments/qwen32b-replay'),str(ROOT/'experiments/stage541-layer-sampling'),str(ROOT/'experiments/qwen32b-capture')]
from send import candidates, check_parts
from stream_native import Normalizer, make_header
from receive_stream import ChunkReader
settings=json.loads((OUT/'settings.json').read_text());job=json.loads((OUT/'job.json').read_text())
check_parts(settings)
if os.name=='nt':
 import ctypes
 k=ctypes.windll.kernel32;k.GetCurrentProcess.restype=ctypes.c_void_p;k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
 assert k.SetProcessAffinityMask(k.GetCurrentProcess(),1<<2)
dest=OUT/'artifacts/layer001-warm1.jsonl.gz';dest.parent.mkdir(exist_ok=True)
normal=Normalizer(settings['remap']);digest=hashlib.sha256();emitted=0;plain_bytes=0;start=time.time()
counts=dict(warm_cpu=0,warm_pim=0,measured_cpu=0,measured_pim=0,lookahead=0)
def save(name,value):(OUT/name).write_text(json.dumps(value,indent=2)+'\n')
try:
 with dest.open('xb') as raw, gzip.GzipFile(fileobj=raw,mode='wb',filename='',mtime=0,compresslevel=1) as output:
  pending=bytearray()
  def emit(data):
   global plain_bytes
   digest.update(data);plain_bytes+=len(data);output.write(data)
  emit((json.dumps(make_header(settings,job),separators=(',',':'))+'\n').encode())
  emit((json.dumps(settings['vm_map'],separators=(',',':'))+'\n').encode())
  with gzip.GzipFile(fileobj=io.BufferedReader(ChunkReader([p['path'] for p in settings['local_parts']]),buffer_size=1024*1024)) as source:
   for seq,line in candidates(source,job['warmup_begin'],job['end']):
    assert seq==job['warmup_begin']+emitted
    pending.extend(normal.line(line,seq,job['warmup_begin']));emitted+=1
    if seq==job['end']:counts['lookahead']+=1
    else:counts[('warm_' if seq<job['begin'] else 'measured_')+('pim' if b'"event":"PIM_OP"' in line else 'cpu')]+=1
    if len(pending)>=1024*1024:emit(bytes(pending));pending.clear()
    if emitted%1000000==0:
     assert raw.tell()<384*1024**2
     progress=dict(emitted=emitted,seconds=time.time()-start,compressed_bytes=raw.tell());save('input-progress.json',progress);print(json.dumps(progress),flush=True)
  if pending:emit(bytes(pending))
 assert emitted==job['end']-job['warmup_begin']+1
 assert counts['measured_pim']==476160 and counts['measured_cpu']+counts['measured_pim']==8094371
 check_parts(settings)
 with dest.open('rb') as f:compressed_hash=hashlib.file_digest(f,'sha256').hexdigest()
 receipt=dict(accepted=True,job={k:v for k,v in job.items() if k!='bands'},emitted=emitted,counts=counts,plain_bytes=plain_bytes,plain_sha256=digest.hexdigest(),compressed_bytes=dest.stat().st_size,compressed_sha256=compressed_hash,seconds=time.time()-start,original_inputs_rehashed=False)
 save('input-receipt.json',receipt);print(json.dumps(receipt,indent=2))
except BaseException as exc:
 save('input-failure.json',dict(error=repr(exc),emitted=emitted,seconds=time.time()-start));raise
