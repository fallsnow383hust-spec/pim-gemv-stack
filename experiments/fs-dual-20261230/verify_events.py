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
    if op=='P':md=max(md,b)
    if op=='Z':
     assert 33<=b<=64
     mz=max(mz,b)
    if op=='A':assert 1<=h<=32
    if op=='Q' and not h:n['miss']+=1
 assert md<=32 and (arm in ('e2','e4') or mz==0)
 if arm in ('e2','e4') and k!='key':assert mz>32
 for tag,field in [('miss','all_stlb_misses'),('P','spp_edges'),('N','spp_candidates'),('Y','spp_late_in_flight'),('S','bp_sent'),('G','bp_granted'),('A','spp_started'),('L','leaf_reads'),('c','retired')]:
  assert n[tag]==r[field],(tag,n[tag],field,r[field])
 return dict(full_depth=md,far_depth=mz,far_outputs=n['Z'],event_counts=dict(n))
