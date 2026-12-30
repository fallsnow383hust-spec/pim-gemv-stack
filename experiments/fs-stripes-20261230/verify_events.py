from collections import Counter
import struct,json
def gate(d,k,arm,r):
 lo,hi=[i['tick'] for i in json.loads((d/'fs-events.json').read_bytes()) if i['name'] in ('warmup_complete','measurement_complete')]
 n=Counter();md=mz=0
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,c,h in struct.iter_unpack('<6Q',buf):
    if not lo<=t<hi:continue
    op=chr(code);n[op]+=1
    if op=='P':md=max(md,b);last=(a,c,h)
    if op=='Z':far=(a,c,h)
    if op=='N':
     assert last[0]==a and (not last[1] or last[1]<=a<=last[2])
    if op=='B' and arm=='oc':
     src=last if c<=32 else far
     assert src[0]==a and (not src[1] or src[1]<=a<=src[2])
    if op=='V':assert c and not (c<=a<=h)
    if op=='Z':
     assert 33<=b<=64
     mz=max(mz,b)
    if op=='A':assert 1<=h<=32
    if op=='Q' and not h:n['miss']+=1
 assert md<=32 and (arm in ('ob','oc') or mz==0)
 if arm in ('ob','oc') and k!='key':assert mz>32
 for tag,field in [('miss','all_stlb_misses'),('P','spp_edges'),('N','spp_candidates'),('Y','spp_late_in_flight'),('S','bp_sent'),('G','bp_granted'),('A','spp_started'),('L','leaf_reads'),('c','retired')]:
  assert n[tag]==r[field],(tag,n[tag],field,r[field])
 assert n['U']==r['stlb_mshr_full_cycles'] and n['T']==r['demand_retries']
 assert n['V']==r['bp_consumed'] and n['O']==r['pf_distance']
 return dict(full_depth=md,far_depth=mz,far_outputs=n['Z'],event_counts=dict(n))
