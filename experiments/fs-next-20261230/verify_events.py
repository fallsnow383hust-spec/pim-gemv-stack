"""Reconcile standalone Next Page events. Only offline accounting uses column extents."""
from collections import Counter,defaultdict
import json,struct
def gate(d,k,arm,r):
 lo,hi=[x['tick'] for x in json.loads((d/'fs-events.json').read_bytes()) if x['name'] in ('warmup_complete','measurement_complete')]
 v0=int(json.loads((d/'receipt.json').read_bytes())['params']['MEASURE_VECTOR_BASE'],16)
 c=Counter();events=Counter();pending={};cmd={};live={};done={};last={};queries={};offer=None
 bins=defaultdict(Counter);leaders=defaultdict(list)
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,x,h in struct.iter_unpack('<6Q',buf):
    if not lo<=t<hi:continue
    op=chr(code);events[op]+=1
    if op in ('P','p','N','A'):
     port='source' if op in ('P','p') else op
     assert last.get(port)!=t
     last[port]=t
    if op=='I':done.clear();offer=None
    if op=='a':cmd[a]=(b,x,h)
    if op=='b':
     assert (3584 if arm=="tail" else 0)<=x<=4032 and x%64==0
     base,stride,vec=cmd[b]
     va=((a-1)<<12)+x
     assert 0<=va-base<32*stride and (va-base)%stride==0
     remain=stride-(vec-v0)
     label='tail' if remain<=4096-x else 'inner'
     c[label+'_qualifying']+=1
     c['offset_'+str(x)]+=1
     if h==0:offer=(a,label,t,x)
     if h==1:c[label+'_tracked']+=1
     if h==2:c[label+'_busy']+=1
    if op=='p':
     assert offer and offer[0]==a
     c[offer[1]+'_selected']+=1
    if op=='N':
     if x:
      assert offer and offer[0]==a
      _,label,stamp,offset=offer
      c['accepted_at_'+str(offset)]+=1
     else:raise AssertionError('non-NPP candidate')
     pending[a]=label,stamp
     c[label+'_queued']+=1
    if op=='A':
     label,stamp=pending.pop(a)
     live[a,b,x]=label,stamp,t
     done.pop(a,None);c[label+'_started']+=1
    if op=='Q':
     group='other'
     if b in cmd:
      base,stride,vec=cmd[b];group=f'{stride//2}_m{(vec-v0)//2}'
     queries[a]=group
     if not h:
      c['miss']+=1;done.pop(a,None);bins[group]['miss']+=1
     else:
      bins[group]['timely']+=1
      if a in done:
       label,stamp,start=done.pop(a)
       bins[group][label+'_timely']+=1
       c[label+'_timely']+=1
       leaders[label].append((t-stamp)//286)
      else:c['not_paired']+=1
    if op=='Y':
     label,stamp,start=live.pop((a,b,x))
     c[label+'_late']+=1;bins[queries[a]][label+'_late']+=1
    if op=='X' and (a,b,x) in live:done[a]=live.pop((a,b,x))
 assert events['p'] and not events['O'] and not events['P'] and not events['Z'] and not events['S'] and not events['G']
 for total,key in [(events['O'],'pf_distance'),(c['miss'],'all_stlb_misses'),(events['p']+events['P'],'spp_edges'),(events['N'],'spp_candidates'),(events['A'],'spp_started'),(events['Y'],'spp_late_in_flight'),(events['T'],'demand_retries'),(events['c'],'retired')]:
  assert total==r[key],(total,key,r[key])
 if k=='moe':
  assert events['b']==r['matrix_4k']//(8 if arm=='tail' else 1)
  assert sum(row['miss'] for g,row in bins.items() if g!='other' and not g.endswith('_m0'))==r['m_gt_zero_stlb_misses']
 assert c['inner_started']+c['tail_started']==r['spp_started']>0
 assert c['inner_queued']+c['tail_queued']==r['spp_candidates']
 assert r['pf_distance']==r['pf_matrix']==r['pf_vector']==r['pf_cpu']==0
 assert not c['not_paired']
 return dict(npp=dict(c),events=dict(events),by_row={g:dict(v) for g,v in bins.items()},
   timely_lead_p50={g:sorted(v)[(len(v)-1)//2] for g,v in leaders.items()})
