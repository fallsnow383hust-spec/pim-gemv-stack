"""Construct the two independent Oracle inputs using retired tiles in the measured pass."""
import struct,json,hashlib
from pathlib import Path
from collections import Counter
def read(p):return json.loads(p.read_bytes())
def stream(d):
 lo,hi=[a['tick'] for a in read(d/'fs-events.json') if a['name'] in ('warmup_complete','measurement_complete')]
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for op,t,a,b,c,h in struct.iter_unpack('<6Q',buf):
    if lo<=t<hi:yield chr(op),t,a,b,c,h

def geometry(d,k):
 addr={};seq=[];cr3=set()
 for op,t,a,b,c,h in stream(d):
  if op=='a':addr[a]=(b,c,h)
  if op=='c':seq.append(addr.pop(a))
  if op=='L':cr3.add(h)
 assert len(cr3)==1 and len(seq)=={'key':5120,'moe':385024}[k]
 i=0;spans=[];first=set();other=set()
 while i<len(seq):
  start,stride,v0=seq[i]
  spans.append((start,start+128*stride))
  assert stride%64==start%64==0
  for row in range(stride//64):
   for block in range(4):
    assert seq[i]==(start+block*32*stride+row*64,stride,v0+row*64)
    i+=1
  for col in range(128):
   a=start+stride*col
   first.add(a>>12)
   other.update(range((a>>12)+1,((a+stride-1)>>12)+1))
 assert len(spans)=={'key':8,'moe':592}[k] and len(first)==len(spans)*128
 if k=='moe':assert not first&other and len(other)==116736
 return seq,spans,first,cr3.pop()

if __name__=='__main__':
 from build import ROOT,OUT,sha,headroom
 for k in ('key','moe'):
  assert headroom()
  d=ROOT/'fs-npp-20261230-v1'/(k+'-npp')
  assert read(d/'receipt.json')['status']=='verified'
  seq,spans,first,root=geometry(d,k)
  lo=next(a['tick'] for a in read(d/'fs-events.json') if a['name']=='warmup_complete')
  for suffix,data in [('ranges',''.join(f'{x} {y}\n' for x,y in sorted(spans))),
                     ('targets',f'{lo} {root}\n'+''.join(f'{v}\n' for v in sorted(first)))]:
   file=OUT/(k+'.'+suffix)
   if file.exists():assert file.read_text()==data
   else:file.write_text(data)
   print(k,suffix,len(spans),len(first),sha(file))
