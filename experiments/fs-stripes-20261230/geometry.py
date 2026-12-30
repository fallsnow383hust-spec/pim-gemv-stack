"""Unordered stripe geometry only. No sequence or demand timing is exported."""
from pathlib import Path
import struct,json
from collections import Counter
def geometry(d):
 addr={};seq=[]
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,s,v in struct.iter_unpack('<6Q',buf):
    if code==97:addr[a]=b,s,v
    if code==99:seq.append(addr[a])
 v0=min(v for b,s,v in seq);spans=set()
 for i in range(0,len(seq),4):
  b,s,v=seq[i]
  assert all(seq[i+j]==(b+s*32*j,s,v) for j in range(4))
  if v==v0:base=b;spans.add((base,base+s*128))
  assert b==base+v-v0 and 0<=v-v0<s
 spans=sorted(spans)
 assert all(a[1]<=b[0] for a,b in zip(spans,spans[1:]))
 return spans
if __name__=='__main__':
 from build import ROOT,OUT
 for k in ('key','qwen','moe'):
  spans=geometry(ROOT/'fs-dual-20261230-v2'/(k+'-e4'))
  print(k,len(spans),flush=True)
  (OUT/(k+'.bounds')).write_text(''.join(f'{x} {y}\n' for x,y in spans))
