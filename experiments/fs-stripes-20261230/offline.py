"""Offline reconstruction. Unredacted candidate files must stay on host."""
from pathlib import Path
from bisect import bisect_left,bisect_right
from collections import defaultdict,Counter
from dataclasses import dataclass
import struct,json,sys,os,re,gzip,csv,math,gc,hashlib
from build import OUT,ROOT,headroom,save,sha
from analyze import read,extract
from slots import audit
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np

def events(d,lo,hi):
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,c,h in struct.iter_unpack('<6Q',buf):
    if lo<=t<hi:yield chr(code),(t-lo)//286,a,b,c,h

def scalar(d,name):
 s=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
 return int(re.search(r'research_walker\.'+name+r'\s+(\d+)',s).group(1))

@dataclass(slots=True)
class Query:
 t:int; vpn:int; stripe:int; column:int; index:int; hit:int; epoch:int
@dataclass(slots=True)
class Prediction:
 t:int; vpn:int; depth:int; src:int; first:int; epoch:int
 queued:int=-1; issue:int=-1; leaf:int=-1; done:int=-1; late:int=-1
 timely:int=-1; soft:int=-1; eviction:int=-1; suppress:int=0; line:int=-1
 fill:int=-1;replaced:int=-1;target:int=-1; actual:int=-1; actual_pos:int=-1; cross:int=0
def qwen_h8(d,lo,hi):
 # Align the two existing observation-only H8 runs by cycle and VPN.
 dp=ROOT/'fs-dp-lines-20261228-v1/qwen'
 assert read(dp/'fs-events.json')==read(d/'fs-events.json')
 queries={};positions={};edges={}
 for op,t,a,b,c,h in events(d,lo,hi):
  if op=='A':
   positions[a]=(b,c);yield 'a',t,a,b,c,h
  elif op=='C':yield 'c',t,a,0,0,0
  elif op=='P':edges[t]=a
  elif op=='Q':queries[t,a]=(b,c)
 slots={};prev=None
 for row in (dp/'events.log').open('rb'):
  f=row.split();tick=int(f[1])
  if tick>=hi:break
  if tick<lo:continue
  t=(tick-lo)//286;op=f[0].decode()
  if op=='S':
   if prev and prev[1]==65535:
    for i in range(prev[0],t):yield 'U',i,0,0,0,0
   prev=(t,int(f[2]));continue
  if op=='I':yield 'I',t,0,0,0,0;continue
  a,x,y=map(int,f[6:9])
  if op in ('P','B','Q'):
   assert edges.pop(t)==a
   yield 'P',t,a,y,0,0
   if op=='P':yield 'N',t,a,y,0,0
  if op in ('D','H'):
   b,c=queries.get((t,a),(0,int(op=='H')))
   assert c==int(op=='H')
   col=99
   if b in positions:
    base,s=positions[b];col=2*next(j for j in range(32) if (base+s*j)>>12==a)
   yield 'Q',t,a,b,col,c
  elif op=='T':yield 'T',t,a,0,0,0
  elif op in ('a','A'):
   slots[x]=(a,y,op=='A')
   if op=='A':yield 'A',t,a,x,y,0
   else:yield 'd',t,a,x,y,0
  elif op=='J':
   assert slots[x][0]==a;yield 'Y',t,a,x,slots[x][1],0
  elif op=='X':
   assert slots[x][0]==a;yield 'X',t,a,x,slots.pop(x)[1],0
  elif op=='L':yield 'L',t,a,y,int(slots[x][2]),0
  elif op=='F':yield 'f',t,a,0,0,0
  elif op=='E':yield 'e',t,a,0,0,0
 assert not edges
 if prev and prev[1]==65535:
  for i in range(prev[0],(hi-lo)//286):yield 'U',i,0,0,0,0

def geometry(d,lo,hi,k,old):
 cmd={};order=[];tags=Counter()
 for op,t,a,b,c,h in events(d,lo,hi):
  tags[op]+=1
  if op==('A' if old else 'a'):cmd[a]=(b,c,h)
  elif op==('C' if old else 'c'):order.append(a)
 spans=[];seq={};v0=int(read(d/'receipt.json')['params']['MEASURE_VECTOR_BASE'],16)
 for i,x in enumerate(order):
  b,s,v=cmd[x]
  if i%4==0 and v==v0:spans.append((i,b,s))
  j=len(spans)-1
  assert b==spans[j][1]+v-v0+s*(i%4)*32 and s==spans[j][2] and v>=v0
  seq[x]=j,i,b,s
 assert len(spans)=={'qwen':568,'moe':592}[k]
 ranges=defaultdict(list)
 # A page can be shared by columns, including columns from adjacent stripes.
 # Logical index = (retirement ordinal * 32 + local column). Each column
 # advances by 64 bytes every quartet. Include hits invisible at the STLB.
 for j,(i,b,s) in enumerate(spans):
  assert (spans[j+1][0] if j+1<len(spans) else len(order))-i==4*(s//64)
  for col in range(128):
   p=b+s*col
   for vpn in range(p>>12,((p+s-1)>>12)+1):
    begin=max(0,(vpn*4096-p)//64);end=min(s//64,((vpn+1)*4096-p)//64)
    ranges[vpn].append((i*32+col+128*begin,i*32+col+128*(end-1),j))
 return seq,ranges,tags,spans
def next_ref(ranges,vpn,index):
 best=10**13;dest=-1
 for begin,end,j in ranges.get(vpn,()):
  if end<=index:continue
  idx=begin if begin>index else begin+128*((index-begin)//128+1)
  if idx<best:best=idx;dest=j
 return (dest,best if dest>=0 else -1)
def scan(k,arm,d):
 tag=d.name;old=arm=='h8'
 r=extract(d,k)
 lo,hi=[row['tick'] for row in read(d/'fs-events.json') if row['name'] in ('warmup_complete','measurement_complete')]
 seq,ranges,tags,spans=geometry(d,lo,hi,k,old)
 if old:tags=Counter();r['bp_sent']=0
 print(tag,'tags',tags,flush=True)
 n=r['cycles'];q=[];qby=defaultdict(list);ps=[];root=-1;first={};epoch=0
 pend={};assigned={};returned={};last={};offered={};soft=[];cache={};fills=defaultdict(list);ev=defaultdict(list);used=defaultdict(list)
 # Outstanding work includes the FIFO before demand allocation, so caps occupancy from above.
 work=np.zeros(n+2,np.int16);busy=np.zeros(n+2,np.bool_)
 counter=Counter();full=[];retry=[]
 eviction={};aux={};demand_life=[];qtime={}
 for op,t,a,b,c,h in (qwen_h8 if old else events)(d,lo,hi):
  if old:tags[op]+=1
  if op=='I':
   epoch+=1;first.clear();root=-1;returned.clear()
  elif op=='Q':
   j=col=idx=-1
   if b and b in seq:
    j,ix,addr,s=seq[b]
    col=(ix%4)*32+c//2;idx=ix*32+c//2
    if (addr+s*(c//2))>>12!=a:
     c=2*next(u for u in range(32) if (addr+s*u)>>12==a)
     counter['col_reconstructed']+=1;col=ix%4*32+c//2;idx=ix*32+c//2
   z=Query(t,a,j,col,idx,h,epoch)
   if h:
    busy[t]=1
    if a in returned:returned.pop(a).timely=t
    else:counter['unpaired_hit']+=1
   else:
    qtime[a]=t;work[t]+=1;returned.pop(a,None)
   root=len(q);qby[a].append((t,root));q.append(z)
  elif op=='O':
   if root<0 or q[root].vpn!=a:counter['bad_root']+=1
  elif op in ('P','Z'):
   p=Prediction(t,a,b,root,first.setdefault(a,t),epoch);ps.append(p)
   if arm.startswith('o') and root>=0:
    j=q[root].stripe
    if j>=0:
     _,base,s=spans[j]
     if (c,h)!=(base>>12,(base+s*128-1)>>12):counter['bad_bounds']+=1
   last[a,b]=p
  elif op=='N':
   p=last[a,b];assert p.t==t;p.queued=t;pend[a]=p
  elif op=='V':last[a,b].suppress=1
  elif op=='A':
   p=pend.pop(a);assert old or p.depth==h
   p.issue=t;assigned[a,b,c]=p;work[t]+=1;returned.pop(a,None)
  elif op=='Y':
   p=assigned[a,b,c];assert q[-1].t==t and q[-1].vpn==a
   p.late=t;work[t]-=1;busy[t]=1
  elif op=='L':
   used[b].append(t)
   if c:
    for key,p in assigned.items():
     if key[0]==a:p.leaf=t;p.line=b
   else:aux[a]=t
  elif op=='f':
   if a in returned:returned[a].fill=t;eviction[a]=returned[a]
  elif op=='e':
   if a in eviction:eviction.pop(a).replaced=t
  elif op=='X':
   work[t]-=1
   p=assigned.pop((a,b,c),None)
   if p:
    p.done=t
    if p.late<0:returned[a]=p
   else:demand_life.append((qtime.get(a,-1),aux.pop(a,t),t))
  elif op=='B':offered[b,t,a]=last[a,c]
  elif op=='S':
   p=offered[a,t,b];p.soft=t;soft.append((p,a,h))
  elif op in ('H','K','J'):cache[a,t]=op
  elif op=='F':fills[a].append((t,b,c,h))
  elif op=='E':ev[a].append(t)
  elif op=='U':full.append(t)
  elif op=='T':retry.append(t)
  elif op=='d':qtime[a]=t
 print('mapping',tag,counter,'left',len(assigned),flush=True)
 assert not assigned and tags['Y']==r['spp_late_in_flight']==scalar(d,'stlb_merges')
 assert tags['S']==r['bp_sent'] and tags['A']==r['spp_started']
 assert tags['Q']==r['all_stlb_misses']+r['spp_hits']
 assert tags['X']==tags['A']+r['all_stlb_misses']-tags['Y']
 assert not counter['col_mismatch'] and not counter['bad_bounds']
 del seq,last,pend,offered,returned
 for p,a,h in soft:
  typ=cache[a,p.soft];p.line=a
  if typ!='K':continue
  i=bisect_left(fills[a],(p.soft,))
  if i>=len(fills[a]):continue
  t,ready,rid,tmp=fills[a][i]
  if rid!=h or tmp:continue
  j=bisect_right(ev[a],t);gone=ev[a][j] if j<len(ev[a]) else n
  j=bisect_left(used[a],p.soft);need=used[a][j] if j<len(used[a]) else n
  p.eviction=int(gone<need)
 return summarize(k,arm,d,r,ps,q,qby,soft,ranges,work,busy,full,retry,counter,tags,cache,demand_life)
def bounds(hist,count):
 def take(order):
  value=0;left=count
  for v in order:
   use=min(left,int(hist[v]));left-=use;value+=v*use
  assert not left
  return value
 return [take(range(len(hist))),take(range(len(hist)-1,-1,-1))]
def summarize(k,arm,d,r,ps,q,qby,soft,ranges,work,busy,full,retry,counter,tags,cache,demand_life):
 n=r['cycles'];cross=np.zeros(n+2,np.int16);far=np.zeros(n+2,np.int16)
 cnt=Counter();groups=defaultdict(Counter)
 times=defaultdict(list);rawfirst=set();

 out=OUT/'detail';out.mkdir(exist_ok=True)
 fname=out/(d.name+'.csv.gz')
 with gzip.open(fname,'wt',compresslevel=2,newline='') as fp:
  w=csv.writer(fp);w.writerow('src_stripe src_column src_q dp_depth vpn next_stripe next_logical_index first_epoch_pred pred enqueued effective_pred allocated leaf complete confirmed_fill marked_eviction next_observed_q next_q_stripe timely late soft soft_l2_evict_before_walker'.split())
  prior_root=-2;prefix=0
  for p in ps:
   src=q[p.src] if p.src>=0 else None
   source=src.stripe if src else -1
   col=src.column if src else -1
   j,idx=next_ref(ranges,p.vpn,src.index) if source>=0 else (-1,-1)
   crossflag=j>source>=0


   vs=qby.get(p.vpn,())
   ix=bisect_left(vs,(p.t,));dest=q[vs[ix][1]] if ix<len(vs) else None
   demand=dest.t if dest else -1
   if vs and vs[0][0]>p.t and (p.vpn,p.epoch) not in rawfirst and q[vs[0][1]].epoch==p.epoch:
    rawfirst.add((p.vpn,p.epoch));times['first_raw'].append(vs[0][0]-p.t)
    if crossflag:cnt['first_raw_cross']+=1

   cls=('unattributed' if source<0 else 'same' if j==source else 'next' if j==source+1 else 'further' if j>source else 'past' if p.vpn in ranges else 'outside')
   group=groups[(col//32+1 if source>=0 else 0,8 if p.depth<=8 else 16 if p.depth<=16 else 32 if p.depth<=32 else 64)]
   group[cls]+=1;group['total']+=1
   # An exact position on the observed Q stream does not imply a correct preceding path.
   look=p.src+p.depth
   if 0<=p.src and look<len(q) and q[look].epoch==p.epoch:
    group['position_n']+=1
    if prior_root!=p.src:prefix=0;prior_root=p.src
    if q[look].vpn==p.vpn:
     group['position_correct']+=1
     if prefix+1==p.depth:
      prefix=p.depth;group['exact_prefix']+=1
   if source>=0:
    exact=src.index+p.depth
    if any(begin<=exact<=end and (exact-begin)%128==0 for begin,end,_ in ranges.get(p.vpn,())):group['matrix_position_correct']+=1
   if dest and dest.stripe>source>=0:group['nextQ_cross']+=1
   if dest and dest.stripe>=0:group['matrix_Q_future']+=1
   if p.queued>=0:group['queued']+=1
   if p.issue>=0:
    group['issued']+=1
    if p.timely>=0:group['hits']+=1
    u=max(p.timely,p.late)
    if u>=0:
     times['first_paired'].append(u-p.first)
     times['effective_paired'].append(u-p.t)
     times['allocated_paired'].append(u-p.issue)
     if p.first<p.t:cnt['earlier_other']+=1
     if u-p.first>=23000 and u-p.t<23000:cnt['earlier_23k_only']+=1
     if u-p.t>=23000:cnt['effective_23k']+=1
     if p.timely>=0:
      times['hit_effective'].append(u-p.t)
      if p.fill>=0:times['hit_after_fill'].append(u-p.fill)
     if crossflag:times['cross_effective'].append(u-p.t)
     elif j==source>=0:times['same_effective'].append(u-p.t)

    if p.late>=0:group['late']+=1
    pure=(p.done if p.late<0 else p.late)-p.issue
    cnt['pure']+=pure;cnt['from_pf']+=p.done-p.issue
    if crossflag:
     cnt['cross_pure']+=pure;cnt['cross_from_pf']+=p.done-p.issue
     group['cross_confirmed_fill']+=int(p.fill>=0)
     group['cross_confirmed_eviction']+=int(p.replaced>=0)
     group['cross_issued']+=1;group['cross_hit']+=int(p.timely>=0);group['cross_late']+=int(p.late>=0)
     if p.timely>=0 and (dest is None or dest.t!=p.timely):cnt['hit_q_conflict']+=1
     cross[p.issue]+=1;cross[p.issue+pure]-=1
     if demand-p.issue>=23000:cnt['cross_far_at_issue']+=1
    if demand-p.issue>=23000:
     far[p.issue]+=1;far[min(p.issue+pure,demand-23000+1)]-=1
    if p.timely>=0 and dest and dest.stripe>source>=0:cnt['cross_q_hit']+=1
   if p.soft>=0:
    group['soft']+=1
    if crossflag:
     group['cross_soft']+=1
     group['cross_soft_'+cache[p.line,p.soft]]+=1
     if p.eviction>=0:
      group['cross_soft_resolved']+=1;group['cross_soft_evicted']+=p.eviction
   w.writerow([source,col,src.t if src else -1,p.depth,p.vpn,j,idx,p.first,p.t,p.queued,p.t if p.issue>=0 or p.soft>=0 else -1,p.issue,p.leaf,p.done,p.done if p.timely>=0 else p.fill,p.replaced,demand,dest.stripe if dest else -1,p.timely,p.late,p.soft,p.eviction])
 print('counts',d.name,cnt,flush=True)
 totals=sum(groups.values(),Counter())
 assert totals['issued']==r['spp_started'] and totals['hits']+counter['unpaired_hit']==r['spp_hits']
 assert totals['soft']==r['bp_sent'] and totals['late']==r['spp_late_in_flight']
 cnt.update(totals)
 for key in ['spp_unused_replaced','spp_unfilled','spp_fills','spp_started','spp_hits','spp_late_in_flight','pure_pf_slot_cycles','stlb_mshr_full_cycles','demand_retries']:
  cnt[key]=scalar(d,key)
 assert cnt['pure']==cnt['pure_pf_slot_cycles']
 # Work conservation. Q miss creates a token unless merged (Y), A creates one,
 # X retires one. A failed allocation needs 16 occupants plus a waiting token.
 for x in [work,cross,far]:np.cumsum(x,out=x)
 assert work.min()>=0 and work[-1]==0 and cross.max()<=16
 cnt['all_slots_upper']=int(np.minimum(work,16).sum())
 cnt['all_slots_lower']=cnt['from_pf']+sum(x-(a if a>=0 and (arm not in ("e3","e4") or work[a]<=16) else l) for a,l,x in demand_life)
 if arm not in ('e3','e4'):cnt['all_slots_upper']=cnt['all_slots_lower']
 assert cnt['all_slots_lower']<=cnt['all_slots_upper']
 candidates=np.flatnonzero(work>=16)
 possible=np.flatnonzero((work>16)&~busy)
 print('masks',d.name,len(candidates),cnt['stlb_mshr_full_cycles'],len(possible),cnt['demand_retries'],flush=True)
 # At most one STLB query each tick. Merges and marked hits cannot be retries.
 assert len(candidates)>=cnt['stlb_mshr_full_cycles'] and len(possible)>=cnt['demand_retries']
 if arm.startswith('o') or arm=='h8':
  assert np.isin(full,candidates).all() and np.isin(retry,possible).all()
  candidates=np.array(full,dtype=int);possible=np.array(retry,dtype=int)
 for a,mask,num in [('full',candidates,cnt['stlb_mshr_full_cycles']),('retry',possible,cnt['demand_retries'])]:
  cnt[a+'_possible']=len(mask)
  for label,v in [('cross',cross),('far',far)]:
   hist=np.bincount(v[mask],minlength=17)
   low,high=bounds(hist,num)
   cnt[a+'_'+label+'_min']=low;cnt[a+'_'+label+'_max']=high
 z=cnt['cross_issued']-cnt['cross_late']-cnt['cross_hit']
 other=cnt['issued']-cnt['late']-cnt['hits']-z
 cnt['cross_evicted_min']=max(0,cnt['spp_unused_replaced']-other)
 cnt['cross_evicted_max']=min(z,cnt['spp_unused_replaced'])
 cnt['cross_fill_min']=max(cnt['cross_hit']+cnt['cross_evicted_min'],cnt['cross_issued']-cnt['cross_late']-cnt['spp_unfilled'])
 cnt['cross_fill_max']=cnt['cross_issued']-cnt['cross_late']
 if arm=='h8':
  cnt['cross_fill_min']=cnt['cross_fill_max']=cnt['cross_confirmed_fill']
  cnt['cross_evicted_min']=cnt['cross_evicted_max']=cnt['cross_confirmed_eviction']
 dist={}
 for key,v in times.items():
  v.sort();dist[key]=dict(n=len(v),p50=v[(len(v)-1)//2],p90=v[math.ceil(len(v)*.9)-1],mean=round(sum(v)/len(v),4))
 result=dict(lead=dist,k=k,arm=arm,checks=counter,counts=cnt,tags=tags,detail_sha256=sha(fname),detail_bytes=fname.stat().st_size,
             groups=[dict(pim=i,depth_to=h,**v) for (i,h),v in sorted(groups.items())])
 save(OUT/(d.name+'-metrics.json'),result)
 print(d.name,'OK',cnt['cross_hit'],cnt['cross_soft'],flush=True)

if __name__=='__main__':
 import traceback
 assert headroom()
 fail=[]
 if not (OUT/'h8-slots.json').is_file():
  save(OUT/'h8-slots.json',audit(ROOT/'fs-dp-lines-20261228-v1/qwen'))
 for arm in ('e4','h8','e3','oa','ob','oc'):
  for k in ('qwen','moe'):
   if k=='moe' and arm=='h8':continue
   d=OUT/(k+'-'+arm) if arm.startswith('o') else ROOT/'fs-dual-20261230-v2'/(k+'-'+arm)
   if arm=='h8':d=ROOT/'fs-pte-time-20261229-v1'/k
   if (OUT/(d.name+'-metrics.json')).exists():continue
   assert headroom() and read(d/'receipt.json')['status']=='verified'
   try:scan(k,arm,d)
   except Exception:
    traceback.print_exc();fail.append(d.name)
   gc.collect()
 assert not fail,fail
 print('Verified all event cohorts')
