"""Derive geometry without importing any demand ordering or response times."""
import struct
from build import ROOT,OUT,headroom
def geometry(d):
 addr={};seq=[]
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,s,v in struct.iter_unpack('<6Q',buf):
    if code==97:addr[a]=b,s,v
    if code==99:seq.append(addr[a])
 spans=set()
 assert len(seq)%4==0
 for i in range(0,len(seq),4):
  b,s,v=seq[i]
  assert all(seq[i+j]==(b+s*32*j,s,v) for j in range(4))
  if not i or (b,s,v)!=(seq[i-4][0]+64,seq[i-4][1],seq[i-4][2]+64):
   base=b;v0=v;spans.add((base,base+s*128))
  assert b==base+v-v0 and 0<=v-v0<s
 spans=sorted(spans)
 print(d.name,len(seq),len(spans),sum(a[1]>b[0] for a,b in zip(spans,spans[1:])),flush=True)
 assert all(a[1]<=b[0] for a,b in zip(spans,spans[1:]))
 return spans
if __name__=='__main__':
 for k in ('key','qwen','moe'):
  assert headroom()
  spans=geometry(ROOT/'fs-dual-20261230-v2'/(k+'-e4'))
  content=''.join(f'{x} {y}\n' for x,y in spans)
  p=OUT/(k+'.bounds')
  if p.exists():assert p.read_text()==content
  else:p.write_text(content)
