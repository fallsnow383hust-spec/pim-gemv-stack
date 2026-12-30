"""Check the software targets against every real matrix page transition."""
import json,struct
from collections import Counter
def gate(d,k,arm,r):
 lo,hi=[i['tick'] for i in json.loads((d/'fs-events.json').read_bytes()) if i['name'] in ('warmup_complete','measurement_complete')]
 params=json.loads((d/'receipt.json').read_bytes())['params']
 lead=params['SW_LEAD']
 tally=Counter(); rows={};slots={};hot={};src={};pending={};expected=Counter()
 count=Counter();seq={};first=set();matrix=set();prev=None;last={};n=0
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,c,h in struct.iter_unpack('<6Q',buf):
    if not lo<=t<hi:continue
    op=chr(code);tally[op]+=1
    if op in ('p','P'):
     assert last.get('source')!=t
     last['source']=t
    if op in ('A','N','S'):
     assert last.get(op)!=t
     last[op]=t
    if op=='i':
     if not b:
      n+=1
      if h:first.add(a)
     rows[a,b]=t
     if h and not b:count['prologues']+=1
     if (b==0 and arm=='swa') or (b>0 and arm=='swb'):continue
     if b and (a+b*64)%4096 and (a+c+b*64)%4096:continue
     for col in range(128):
      va=a+col*c+b*64
      if b==0 or va%4096==0:expected[va>>12,b,col]+=1
    elif op=='b':
     assert c<=lead
     if c<lead:assert a in first and c==b
     if b==0:count['first_rows']+=1
     elif c<lead:count['clamped_later_rows']+=1
    elif op=='p':
     assert c<128 and h<=1
     assert (arm!='swa' or b>0) and (arm!='swb' or not b)
     label='startup' if h else 'later' if b else 'boundary'
     count[label+'_generated']+=1
     matrix.add((a,b,c))
     src[t]=label;hot[a,b,c]=t
    elif op=='N':
     if c:assert t in src
     label=src.get(t,'dp')
     pending[a]=(label,t);count[label+'_queued']+=1
    elif op=='A':
     label,stamp=pending.pop(a)
     count[label+'_started']+=1
     slots[b,c]=(a,label,stamp,t)
    elif op=='Y':
     x,label,stamp,start=slots[b,c];assert a==x
     count[label+'_late']+=1
    elif op=='X':slots.pop((b,c),None)
    elif op=='Q' and not h:count['miss']+=1
    elif op=='S':assert arm=='swd' and t in src
    elif op=='O' and b:count['trained_matrix']+=1
 assert tally['i']*4==tally['c']==r['retired']
 assert n=={'key':8,'qwen':568,'moe':592}[k]
 assert not (matrix-set(expected)),len(matrix-set(expected))
 count['expected']=sum(expected.values());count['distinct_seen']=len(matrix)
 count['missing_unique']=len(set(expected)-matrix)
 assert not tally['Z'] and not r['bp_ideal']
 assert tally['O']==r['pf_distance']
 assert tally['O']+tally['z']==r['spp_events_miss']+r['spp_events_hit']
 if arm in ('swc','swd'):assert not r['pf_matrix'] and tally['z']>0
 else:assert not tally['z'] and r['pf_matrix']>0
 for total,key in [(count['miss'],'all_stlb_misses'),(tally['p']+tally['P'],'spp_edges'),(tally['V'],'bp_consumed'),(tally['N'],'spp_candidates'),(tally['Y'],'spp_late_in_flight'),(tally['A'],'spp_started'),(tally['S'],'bp_sent'),(tally['T'],'demand_retries')]:
  assert total==r[key],(total,key,r[key])
 return dict(sw_counts=dict(count),event_counts=dict(tally),stripes=n)
