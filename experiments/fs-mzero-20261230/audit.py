"""Audit the two treatment axes, including predictions arriving before demand."""
from collections import Counter
from bisect import bisect_right
from labels import geometry,read,stream
from build import ROOT,OUT,sha

def audit(d,k,arm,r):
 mask=int(arm[-1])
 old=ROOT/'fs-npp-20261230-v1'/(k+'-npp')
 assert read(old/'fs-events.json')[:3]==read(d/'fs-events.json')[:3]
 seq,spans,first,root=geometry(d,k)
 ranges=sorted(spans)
 assert (OUT/(k+'.ranges')).read_text()==''.join(f'{a} {b}\n' for a,b in ranges)
 targets=list(map(int,(OUT/(k+'.targets')).read_text().split()))
 assert targets[1]==root and set(targets[2:])==first
 entry=read(old/'receipt.json')
 assert all(read(d/'receipt.json')[n]==entry[n] for n in ('kernel','layout','checkpoint_sha'))
 index={s[0]:i for i,s in enumerate(spans)}
 starts=[a for a,b in ranges]
 def stripe(va):
  i=bisect_right(starts,va)-1
  if i<0 or va>=ranges[i][1]:return -1
  return index[starts[i]]
 count=Counter();addr={};reads={};freq=Counter();total=0;seen=set();j=0;tracked={};live={};returned={}
 src=-1;block=0;last=None;outside=False;dest=-1;next_zero=False
 for op,t,a,b,c,h in stream(d):
  if op=='a':addr[a]=b,c,h
  if op=='c':
   assert addr[a]==seq[j];j+=1
  if op=='O':
   src=-1;block=0
   if b and b in addr:
    base,s,_=addr[b];src=stripe(base);assert src>=0
    block=(base-spans[src][0])//(32*s)+1
  if op=='I':
   src=-1;block=0;returned.clear()
  if op=='P':
   last=t,a
   if src>=0:
    assert (c,h)==(spans[src][0]>>12,(spans[src][1]-1)>>12)
   outside=bool(c and (a<c or a>h))
   dest=stripe(a<<12)
   next_zero=outside and src>=0 and dest==src+1 and a in first
   if outside:count['outside_raw']+=1
  if op=='V':
   assert (t,a)==last and outside and c==block and mask&2
   count['suppressed']+=1;count[f'blocked_pim{c}']+=1
   if dest==src+1:count['suppressed_next']+=1
   if next_zero:count['suppressed_next_zero']+=1
  if op=='N':
   if c:label='npp'
   else:
    assert (t,a)==last
    if mask&2:assert not outside
    label='nextzero' if next_zero else 'out' if outside else 'in'
   count[label+'_queued']+=1;tracked[a]=label
  if op=='A':
   name=tracked.pop(a);count[name+'_started']+=1
   live[a,b,c]=name;returned.pop(a,None)
  if op=='Y':
   count[live.pop((a,b,c))+'_late']+=1
  if op=='X' and (a,b,c) in live:returned[a]=live.pop((a,b,c))
  if op=='Q':
   v=returned.pop(a,None)
   if h:count[(v or 'uncertain')+'_hit']+=1
  if op=='L':
   assert h==root
   if a in first:
    seen.add(a);reads[a,b,t]=True;count['eligible']+=1
  if op=='g':
   assert mask&1 and a in first and (a,b,t) in reads and c==root
   count['ideal']+=1
  if op=='R' and (a,b,c) in reads:
   reads.pop((a,b,c));lat=(t-c)//286;total+=lat;freq[lat]+=1
 assert not reads
 assert count['ideal']==r['bp_ideal']==(count['eligible'] if mask&1 else 0)
 assert count['suppressed']==r['bp_consumed']
 assert count['eligible']>0 and count['npp_started']>0
 if k=='moe' and mask&2:assert count['suppressed']>0
 count['first_vpns']=len(first);count['seen_leaf_vpns']=len(seen);count['stripes']=len(spans)
 return dict(audit=dict(count),m0_leaf_avg=total/count['eligible'],m0_leaf_hist=dict(freq),
   range_sha=sha(OUT/(k+'.ranges')),target_sha=sha(OUT/(k+'.targets')))
