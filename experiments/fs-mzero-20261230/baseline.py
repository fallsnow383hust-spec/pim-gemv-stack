"""Reconstruct missing source limits on the unmodified NPP control. No simulation."""
from collections import Counter
from bisect import bisect_right
from labels import geometry,read,stream
from build import ROOT,OUT,sha

def audit(d,k,r):
 seq,spans,first,root=geometry(d,k)
 ranges=sorted(spans)
 assert (OUT/(k+'.ranges')).read_text()==''.join(f'{a} {b}\n' for a,b in ranges)
 targets=list(map(int,(OUT/(k+'.targets')).read_text().split()))
 assert targets[1]==root and set(targets[2:])==first
 index={s[0]:i for i,s in enumerate(spans)}
 starts=[a for a,b in ranges]
 def stripe(va):
  i=bisect_right(starts,va)-1
  if i<0 or va>=ranges[i][1]:return -1
  return index[starts[i]]
 count=Counter();addr={};reads={};freq=Counter();total=0;seen=set();j=0;tracked={};live={};returned={}
 source_row=-1;src=-1;block=0;last=None;outside=False;dest=-1;next_zero=False
 for op,t,a,b,c,h in stream(d):
  if op=='a':addr[a]=b,c,h
  if op=='c':
   assert addr[a]==seq[j];j+=1
  if op=='O':
   src=-1;block=0
   source_row=-1
   if b and b in addr:
    base,s,_=addr[b];src=stripe(base);assert src>=0
    source_row=(base-spans[src][0])%s//2
    block=(base-spans[src][0])//(32*s)+1
  if op=='I':
   src=-1;block=0;returned.clear()
  if op=='P':
   last=t,a
   if src>=0:
    c,h=spans[src][0]>>12,(spans[src][1]-1)>>12
   else:c=h=0
   outside=bool(c and (a<c or a>h))
   dest=stripe(a<<12)
   next_zero=outside and src>=0 and dest==src+1 and a in first
   if outside:count['outside_raw']+=1
  if op=='N':
   if c:label='npp'
   else:
    assert (t,a)==last
    label='nextzero' if next_zero else 'out' if outside else 'in'
   count[label+'_queued']+=1;tracked[a]=(label,block,src,source_row if not c else -1)
  if op=='A':
   name,orig,idx,row=tracked.pop(a);count[name+'_started']+=1
   if name=='nextzero':count['nextzero_started_pim'+str(orig)]+=1
   live[a,b,c]=name,orig,idx,row;returned.pop(a,None)
  if op=='Y':
   count[live.pop((a,b,c))[0]+'_late']+=1
  if op=='X' and (a,b,c) in live:returned[a]=live.pop((a,b,c))
  if op=='Q':
   v=returned.pop(a,None)
   if h:
    count[(v[0] if v else 'uncertain')+'_hit']+=1
    if v and b in addr:
     va,stride,_=addr[b]
     dst=stripe(va)
     row=(va-spans[dst][0])%stride//2
     part='first' if row==0 else 'later'
     count[v[0]+'_'+part]+=1
     if v[0] in ('out','nextzero') and dst==v[2]+1:
      count['to_next_'+part]+=1
      count['to_next_'+part+'_pim'+str(v[1])]+=1
      count['to_next_'+part+'_from_'+('first' if v[3]==0 else 'later')]+=1
    if v and v[0]=='nextzero':
     count['nextzero_hit_pim'+str(v[1])]+=1
     if b in addr and stripe(addr[b][0])==v[2]+1 and (addr[b][0]-spans[v[2]+1][0])%addr[b][1]==0:
      count['nextzero_confirmed']+=1
  if op=='L':
   assert h==root
   if a in first:
    seen.add(a);reads[a,b,t]=True;count['eligible']+=1
  if op=='R' and (a,b,c) in reads:
   reads.pop((a,b,c));lat=(t-c)//286;total+=lat;freq[lat]+=1
 assert not reads
 assert r['bp_ideal']==r['bp_consumed']==0
 assert sum(count[p+'_started'] for p in ('in','out','nextzero','npp'))==r['spp_started']
 count['first_vpns']=len(first);count['seen_leaf_vpns']=len(seen);count['stripes']=len(spans)
 return dict(audit=dict(count),m0_leaf_avg=total/count['eligible'],m0_leaf_hist=dict(freq),
   range_sha=sha(OUT/(k+'.ranges')),target_sha=sha(OUT/(k+'.targets')))

if __name__=='__main__':
 from build import headroom,save
 assert headroom()
 d=ROOT/'fs-npp-20261230-v1/moe-npp'
 data=audit(d,'moe',read(d/'result.json'))
 assert not (OUT/'baseline.json').exists()
 save(OUT/'baseline.json',data)
 print(data['audit'])
