"""Reconstruct the published Qwen H8+DP full and retry snapshots without resimulation."""
from collections import Counter,defaultdict
from bisect import bisect_right
from pathlib import Path
import json
def audit(p):
 lo,hi=[r['tick'] for r in json.loads((p/'fs-events.json').read_bytes()) if r['name'] in ('warmup_complete','measurement_complete')]
 def events():
  for row in (p/'events.log').open('rb'):
   if row[:1] not in b'SAHaDTIFEeXf':continue
   a=row.split();t=int(a[1])
   if t>=hi:break
   if t>=lo:yield a[0],(t-lo)//286,a
 seen=defaultdict(list);retries=[];evicted={};hit={};active={};filled={};n=Counter()
 for op,t,a in events():
  if op==b'S':continue
  if op==b'T':retries.append(t);continue
  if op==b'I':filled.clear();continue
  k=tuple(a[2:7])
  if op in (b'D',b'H'):seen[k].append(t)
  if op==b'A': active[k]=t
  if op==b'F' and k in active:filled[k]=active[k]
  if op==b'E' and k in filled:evicted[filled[k]]=t
  if op in (b'f',b'E',b'e'):filled.pop(k,None)
  if op==b'H' and k in filled:hit[filled.pop(k)]=t
  # F is logged after X within complete(). Match the latest A with the same key.
 slots=[None]*16;staged={};hist=Counter();byretry=Counter();total=Counter();cuts=[128,512,4096,16384,23000,23001,32768,65536];rc=Counter()
 def sample(t,b,a,pure):
  if b<=t or a!=65535:return
  ln=b-t
  total['full']+=ln
  i,j=bisect_right(retries,t-1),bisect_right(retries,b-1)
  total['retry']+=j-i
  far=[];ready=[]
  for s in range(16):
   if not pure>>s&1:continue
   issued,nextd,consume=slots[s]
   total['pure']+=ln
   if nextd is None:total['censored']+=ln;continue
   for c in cuts:
    total[str(c)]+=max(0,min(ln,nextd-c-t+1))
   if nextd-issued>=23000:total['at_alloc']+=ln
   if nextd>=t+23000:far.append(min(b,nextd-23000+1))
   if consume:
    h=max(0,min(ln,consume-23000-t+1))
    total['future_hit']+=h
    total['retry_hit']+=bisect_right(retries,t+h-1)-i if h else 0
   e=max(0,min(ln,nextd-23000-t+1))
   if e:
    retries_in=bisect_right(retries,t+e-1)-i
    total['retry_far']+=retries_in
    kind='consumed' if issued in hit else 'evicted' if issued in evicted else 'other'
    total['far_'+kind]+=e;total['retry_far_'+kind]+=retries_in
  count=len(far);x=t
  for y in sorted(far)+[b]:
   hist[count]+=y-x
   byretry[count]+=bisect_right(retries,y-1)-bisect_right(retries,x-1)
   x=y;count-=1
 prev=None
 for op,t,a in events():
  if op==b'A':
   ts=seen[tuple(a[2:7])];ix=bisect_right(ts,t)
   staged[int(a[7])]=(t,ts[ix] if ix<len(ts) else None,hit.get(t))
  elif op==b'a':staged[int(a[7])]=None
  elif op==b'S':
   if prev:sample(prev[0],t,*prev[1:])
   for j,v in staged.items():slots[j]=v
   staged.clear()
   prev=t,int(a[2]),int(a[3])
 if prev:sample(prev[0],(hi-lo)//286,*prev[1:])
 result=dict(totals=total,hist=hist,retry_hist=byretry,all_retry=len(retries),matched_hits=len(hit),matched_evicted=len(evicted))
 assert not set(hit).intersection(evicted)
 assert total['full']==873974 and sum(k*v for k,v in hist.items())==total['23000']
 return result
if __name__=='__main__':
 import sys
 print(json.dumps(audit(Path(sys.argv[1]))))
