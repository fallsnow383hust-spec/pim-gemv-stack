"""Validate the six new arms and link to the archived controls. Python 3.11+."""
import io,csv,json,sys,hashlib,zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from analyze import read,extract
def check(ev,write=False):
 here=Path(__file__).resolve().parent
 def table(name,data):
  fields=list(dict.fromkeys(x for row in data for x in row))
  fd=io.StringIO()
  out=csv.DictWriter(fd,fieldnames=fields,lineterminator='\n',restval='0')
  out.writeheader();out.writerows(data)
  raw=fd.getvalue().encode()
  if write:(ev/name).write_bytes(raw)
  assert (ev/name).read_bytes()==raw,name
 hist=ev.parent.parent/'20261229/fs-pte-time/stats.zip'
 prev=ev.parent/'fs-dual/stats.zip'
 if not prev.is_file():prev=Path('../fs-dual-20261230/verified/stats.zip')
 if not hist.is_file():hist=Path('../fs-pte-time-20261229/verified/stats.zip')
 results=[];summary=[];groups=[];leads=[];moments=[]
 with TemporaryDirectory() as tmp,zipfile.ZipFile(ev/'stats.zip') as z,zipfile.ZipFile(prev) as dual,zipfile.ZipFile(hist) as base:
  tmp=Path(tmp);assert z.testzip() is None
  for fn,sha in json.loads(z.read('scripts.json')).items():assert hashlib.sha256((here/fn).read_bytes()).hexdigest()==sha
  for n in z.namelist():
   assert '..' not in Path(n).parts and not n.startswith('/') and 'events.log' not in n
   z.extract(n,tmp)
  build=read(tmp/'build-bp/build-result.json')
  assert build['status']=='complete'
  for path,(_,h) in read(here/'sources.json').items():assert build['source_sha256'][path[4:]]==h
  for a in ('oa','ob','oc'):
   d=tmp/('key-'+a)
   assert read(d/'receipt.json')['status']=='verified'
   assert read(d/'result.json')['max_abs_delta_vs_control']<=1e-8
   assert extract(d,'key')['cycles']==read(d/'result.json')['cycles']
  for k in ('qwen','moe'):
   raw={}
   for a in ('h8','e3','e4','oa','ob','oc'):
    tag=k+'-'+a
    if a in ('h8','e3','e4'):
     path='history/'+k if a=='h8' else tag
     for fn in ('receipt.json','pim-roi.json','pim-warmup.json','stats.txt','fs-events.json','board.pc.com_1.device'):
      (base if a=='h8' else dual).extract(path+'/'+fn,tmp)
     d=tmp/path
    else:d=tmp/tag
    r=extract(d,k);raw[a]=r
    rec=read(d/'receipt.json')
    assert rec['status']=='verified'
    if a=='h8':
     prior=rec;serial=(d/'board.pc.com_1.device').read_bytes()
     assert r['cycles']=={'qwen':20089671,'moe':15979915}[k]
    assert all(rec[x]==prior[x] for x in ('checkpoint_sha','layout','kernel'))
    assert (d/'board.pc.com_1.device').read_bytes()==serial
    params=rec['params']
    assert [params[x] for x in ('THP','EARLY_TRANSLATE','DTLB_MSHRS','STLB_MSHRS','PWQ','PREDICTOR','PLT','SBFP','L1_COMPRESSION','MAX_PREFETCH_QUOTA')]==[1,1,8,16,4,'dp',0,0,0,16]
    if a[0]=='o':
     assert rec['elf']==build['binary_sha256']
     assert read(d/'fs-exit.json')['drained']
     assert params['STRIPE_MODE']==['oa','ob','oc'].index(a)+1
     v=read(d/'result.json')
     assert all(v[n]==x for n,x in r.items())
     assert v['full_depth']<=32 and v['far_depth']<=(0 if a=='oa' else 64)
     assert (v['bp_sent']>0)==(a!='oa')
     for op,key in [('U','stlb_mshr_full_cycles'),('T','demand_retries'),('A','spp_started'),('V','bp_consumed'),('O','pf_distance')]:
      assert v['event_counts'].get(op,0)==v[key]
    contrast='e4' if a in ('ob','oc') else 'h8'
    row=dict(workload=k,arm=a,cycles=r['cycles'],ref=contrast,throughput_pct=round(100*(raw[contrast]['cycles']/r['cycles']-1),6),cycle_change=r['cycles']-raw[contrast]['cycles'])
    for field in ('spp_edges','spp_started','spp_hits','spp_late_in_flight','spp_late_slot_cycles','spp_unfilled','all_stlb_misses','stlb_mshr_full_cycles','demand_retries','leaf_reads','bp_sent','bp_consumed','l2.blockedCycles::no_mshrs','dmaReadTxs','dmaWriteTxs'):
     row[field]=r.get(field,0)
    results.append(row)
    if (k,a)==('moe','h8'):continue
    info=read(tmp/(d.name+'-metrics.json'))
    assert (info['k'],info['arm'])==(k,a)
    c=info['counts'];m=info['groups']
    for field,val in [('issued',r['spp_started']),('soft',r.get('bp_sent',0)),('hits',r['spp_hits']-info['checks'].get('unpaired_hit',0)),('late',r['spp_late_in_flight']),('total',r['spp_edges']+info['tags'].get('Z',0))]:
     assert sum(x.get(field,0) for x in m)==val==c.get(field,0),(tag,field,val)
    assert c['pure']==c['pure_pf_slot_cycles']
    for x in m:
     assert sum(x.get(cl,0) for cl in ('same','next','further','outside','past','unattributed'))==x['total']
     groups.append(dict(workload=k,arm=a,**x))
    for typ,h in info['lead'].items():leads.append(dict(workload=k,arm=a,kind=typ,**h))
    # Replacement counters can include warmup lines and surplus entries.
    # Allow the entire initial STLB and 16 outstanding translations to be unpaired.
    if a!='h8':
     assert b'stlb_entries=1536' in base.read('history/'+k+'/config.ini')
     c['cross_evicted_min']=max(0,c['cross_evicted_min']-1536-16)
    else:
     m=read(tmp/'h8-slots.json')
     unknown=c['spp_unused_replaced']-m['matched_evicted']
     c['cross_evicted_max']=min(c['cross_fill_max']-c.get('cross_hit',0),c['cross_evicted_min']+unknown)
    summary.append(dict(workload=k,arm=a,**c))
  s=read(tmp/'h8-slots.json');c=s['totals']
  assert c['far_consumed']+c['far_evicted']==c['23000'] and c['retry_far_consumed']+c['retry_far_evicted']==c['retry_far']
  assert c['full']==873974 and c['retry']==s['all_retry']==77045
  for tag,denom,key in [('hist','full','23000'),('retry_hist','retry','retry_far')]:
   vals=[s[tag].get(str(i),0) for i in range(17)]
   assert sum(vals)==c[denom] and sum(i*v for i,v in enumerate(vals))==c[key]
   for i,x in enumerate(vals):moments.append(dict(sample=denom,far_slots=i,cycles=x,percent=round(100*x/c[denom],6)))
 table('results.csv',results);table('resources.csv',summary);table('stripe_depth.csv',groups);table('lead.csv',leads);table('slots.csv',moments)
 print('verified',len(results),'rows',len(groups),'source and depth bins')
if __name__=='__main__':check(Path(sys.argv[1]),'--save' in sys.argv)
