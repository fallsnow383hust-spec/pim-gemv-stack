"""Compare actual per-tile misses by command ordinal and local column. Keep all addresses private."""
from build import ROOT,OUT,headroom,save
from collections import Counter,defaultdict
import struct,json
def read(p):return json.loads(p.read_bytes())
def scan(k,d):
 assert headroom()
 lo,hi=[e['tick'] for e in read(d/'fs-events.json') if e['name'] in ('warmup_complete','measurement_complete')]
 base=int(read(d/'receipt.json')['params']['MEASURE_VECTOR_BASE'],16)
 inflight={};wait={};delays=defaultdict(list)
 old=k=='h8';active={};order={};miss=[];count=Counter()
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,c,h in struct.iter_unpack('<6Q',buf):
    if not lo<=t<hi:continue
    if code==(65 if old else 97):active[a]=b,c,h
    if code==(67 if old else 99):order[a]=len(order)
    if code==76:inflight[a]=t
    if code==82:
     inflight.pop(a,None)
     if a in wait:
      start,label=wait.pop(a)
      if start>=c:delays[label].append((start,t,c))
    if code==81 and not (c if old else h) and b in active:
     s,stride,vec=active[b]
     col=next(i for i in range(32) if (s+i*stride)>>12==a)
     assert vec>=base and vec-base<stride and (vec-base)%64==0
     if a in inflight:wait[a]=(t,'later' if vec>base else 'first')
     miss.append((b,col))
 assert len(order)==385024
 shape=[None]*len(order);universe=Counter()
 for inst,pos in order.items():
  addr,s,v=active[inst];shape[pos]=(addr,s,v)
  if (v-base)%4096==0:universe[s//2,(v-base)//2]+=32
 mapping={}
 for inst,col in miss:
  addr,s,v=active[inst];g=(s//2,(v-base)//2)
  assert (order[inst],col) not in mapping
  mapping[order[inst],col]=g;count[g]+=1
 assert sum(universe.values())==192512
 if old:assert sum(n for (_,m),n in count.items() if m>0)==90927
 print(k,len(mapping),count,flush=True)
 def stats(arr):
  finish=acc=0
  for start,end,_ in sorted(arr):
   acc+=max(0,end-max(finish,start));finish=max(finish,end)
  return dict(n=len(arr),pattern8_12=sum(q-l==8*286 and r-l==12*286 for q,r,l in arr),
    wait_sum=sum(r-q for q,r,l in arr)//286,wait_union=acc//286,short=sum(r-q<=8*286 for q,r,l in arr))
 save(OUT/(k+'-inflight.json'),{k:stats(v) for k,v in delays.items()})
 return mapping,shape,universe
def compare():
 old,shape,u=scan('h8',ROOT/'fs-pte-time-20261229-v1/moe')
 report={}
 for name,d in [('npp',OUT/'moe-npp'),('swa',ROOT/'fs-sw-20261230-v1/moe-swa')]:
  if not (d/'result.json').exists():continue
  r=read(d/'result.json')
  x,sh,uu=scan(name,d)
  assert shape==sh and u==uu
  assert sum(m>0 for s,m in x.values())==r['m_gt_zero_stlb_misses']
  assert sum(m==0 for s,m in x.values())==r['m_zero_stlb_misses']
  rows=[]
  for g in sorted(set(u)|set(old.values())|set(x.values())):
   a={i for i,v in old.items() if v==g};b={i for i,v in x.items() if v==g}
   rows.append(dict(M=g[0],m=g[1],transitions=u[g],h8=len(a),after=len(b),still=len(a&b),eliminated=len(a-b),introduced=len(b-a)))
  report[name]=rows
 save(OUT/'row-comparison.json',report)
if __name__=='__main__':compare()
