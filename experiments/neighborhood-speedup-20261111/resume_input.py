"""Retain the failed 384MiB preparation; append its verified prefix into a new input."""
import gzip,hashlib,io,json,os,re,shutil,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
sys.path[:0]=[str(ROOT/'experiments/qwen32b-replay'),str(ROOT/'experiments/stage541-layer-sampling'),str(ROOT/'experiments/qwen32b-capture')]
from send import candidates,check_parts
from stream_native import Normalizer
from receive_stream import ChunkReader
settings=json.loads((OUT/'settings.json').read_text());job=json.loads((OUT/'job.json').read_text());check_parts(settings)
artifact=(OUT/'artifacts').resolve();dest=artifact/'layer001-warm1.jsonl.gz';prefix=artifact/'input-prefix-r1.gz'
assert dest.parent==prefix.parent==artifact and dest.is_file() and not prefix.exists()
assert json.loads((OUT/'input-failure.json').read_text())['emitted']==19000000
dest.rename(prefix);shutil.copyfile(prefix,dest)
if os.name=='nt':
 import ctypes
 k=ctypes.windll.kernel32;k.GetCurrentProcess.restype=ctypes.c_void_p;k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t];assert k.SetProcessAffinityMask(k.GetCurrentProcess(),1<<2)
counts=dict(warm_cpu=0,warm_pim=0,measured_cpu=0,measured_pim=0,lookahead=0);emitted=0;plain_bytes=0;digest=hashlib.sha256();start=time.time()
with gzip.open(prefix,'rb') as f:
 header,vm=f.readline(),f.readline();digest.update(header);digest.update(vm);plain_bytes=len(header)+len(vm);pending=b'';tail=None
 while True:
  block=f.read(4*1024*1024)
  if not block:break
  digest.update(block);plain_bytes+=len(block);value=pending+block;at=value.rfind(b'\n');assert at>=0;pending=value[at+1:];full=value[:at+1]
  pim=full.count(b'"event":"PIM_OP"');cpu=full.count(b'"event":"CPU_INSTR"')
  assert pim+cpu==full.count(b'\n');counts['warm_pim']+=pim;counts['warm_cpu']+=cpu;emitted+=pim+cpu;tail=full[full.rfind(b'\n',0,len(full)-1)+1:]
 assert not pending
 assert int(re.search(rb'"event_seq":([0-9]+)',tail)[1])==emitted-1
 assert emitted<job['begin']-job['warmup_begin']
print(json.dumps(dict(resuming_after=emitted,prefix_plain_bytes=plain_bytes,seconds=time.time()-start)),flush=True)
normal=Normalizer(settings['remap']);first=job['warmup_begin']+emitted
with dest.open('ab') as raw,gzip.GzipFile(fileobj=raw,mode='wb',filename='',mtime=0,compresslevel=1) as output:
 pending=bytearray()
 def emit(data):
  global plain_bytes
  digest.update(data);plain_bytes+=len(data);output.write(data)
 with gzip.GzipFile(fileobj=io.BufferedReader(ChunkReader([p['path'] for p in settings['local_parts']]),buffer_size=1024*1024)) as source:
  for seq,line in candidates(source,first,job['end']):
   assert seq==job['warmup_begin']+emitted
   pending.extend(normal.line(line,seq,job['warmup_begin']));emitted+=1
   if seq==job['end']:counts['lookahead']+=1
   else:counts[('warm_' if seq<job['begin'] else 'measured_')+('pim' if b'"event":"PIM_OP"' in line else 'cpu')]+=1
   if len(pending)>=1024*1024:emit(bytes(pending));pending.clear()
   if emitted%1000000==0:
    assert raw.tell()<768*1024**2
    progress=dict(emitted=emitted,seconds=time.time()-start,compressed_bytes=raw.tell(),attempt='resume-r2');(OUT/'input-progress.json').write_text(json.dumps(progress)+'\n');print(json.dumps(progress),flush=True)
 if pending:emit(bytes(pending))
assert emitted==job['end']-job['warmup_begin']+1==27121568
assert counts['measured_pim']==476160 and counts['measured_cpu']+counts['measured_pim']==8094371
assert counts['warm_cpu']+counts['warm_pim']==19027196
check_parts(settings)
with dest.open('rb') as f:compressed_hash=hashlib.file_digest(f,'sha256').hexdigest()
receipt=dict(accepted=True,job={k:v for k,v in job.items() if k!='bands'},emitted=emitted,counts=counts,plain_bytes=plain_bytes,plain_sha256=digest.hexdigest(),compressed_bytes=dest.stat().st_size,compressed_sha256=compressed_hash,seconds=time.time()-start,original_inputs_rehashed=False,gzip_members=2,preparation_failure_preserved=True,new_derived_input_cap_bytes=768*1024**2)
(OUT/'input-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt,indent=2))
