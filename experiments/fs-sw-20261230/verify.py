"""Read-only, check the stats, stage boundaries and linked per-row aggregates."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,zipfile,csv,io,hashlib,re,sys
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(ev,save=False):
 here=Path(__file__).resolve().parent
 def table(name,rows):
  buf=io.StringIO()
  w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
  w.writeheader();w.writerows(rows)
  data=buf.getvalue().encode()
  if save:(ev/name).write_bytes(data)
  assert (ev/name).read_bytes()==data
 with TemporaryDirectory() as t, zipfile.ZipFile(ev/'stats.zip') as z:
  tmp=Path(t)
  assert z.testzip() is None
  for path in z.namelist():
   assert '..' not in Path(path).parts and not Path(path).is_absolute() and not path.endswith('events.log')
   z.extract(path,tmp)
  for kind in ('npp','sw'):
   for path,checksum in read(tmp/kind/'scripts.json').items():assert sha(here/kind/path)==checksum
   build=read(tmp/kind/'build-bp/build-result.json')
   assert build['status']=='complete'
   for path,(_,h) in read(here/kind/'sources.json').items():
    assert build['source_sha256'][path[4:]]==h
   for key in (tmp/kind).glob('key-*'):
    if not key.is_dir():continue
    rec=read(key/'receipt.json')
    assert rec['elf']==build['binary_sha256']
    if key.name=='key-swc':
     a=read(tmp/kind/'key-swc-review.json')
     assert a['raw_sha256']==sha(key/'receipt.json') and rec['status']=='failed'
     r=a['checks']
     assert r['ending_pure']==4 and r['initial_pure']==r['post_residual']==0
    else:
     assert rec['status']=='verified'
     r=read(key/'result.json')
    assert r['max_abs_delta_vs_control']<=1e-8 and not r['dmaReadTxs'] and not r['dmaWriteTxs']
  base=read(tmp/'h8/receipt.json');results=[];rows=[]
  for k,path in [('h8','h8'),('npp','npp/moe-npp'),('swa','sw/moe-swa'),('o8','o8')]:
   d=tmp/path;rec=read(d/'receipt.json');p=rec['params']
   assert all(rec[key]==base[key] for key in ('layout','kernel','checkpoint_sha'))
   assert [p[x] for x in ('THP','EARLY_TRANSLATE','DTLB_MSHRS','STLB_MSHRS','PWQ')]==[1,1,8,16,4]
   assert p['STLB_ORACLE']==int(k=='o8')
   assert read(d/'fs-exit.json')['drained']
   assert (d/'board.pc.com_1.device').read_bytes()==(tmp/'h8/board.pc.com_1.device').read_bytes()
   txt=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
   def val(name):
    m=re.search(r'^'+re.escape(name)+r'\s+(\d+)\s',txt,re.M);assert m,name
    return int(m[1])
   def stat(key):return val('board.processor.switch.core.mmu.research_walker.'+key)
   ticks={a['name']:a['tick'] for a in read(d/'fs-events.json')}
   cyc=val('board.processor.switch.core.numCycles')
   assert 286*cyc==ticks['measurement_complete']-ticks['warmup_complete']==val('simTicks')
   assert stat('matrix_4k')==12320768 and not stat('matrix_2m')
   for key in ('dmaReadTxs','dmaWriteTxs','dmaReadBytes','dmaWriteBytes'):
    assert not val('board.pc.south_bridge.ide.disks.IdeDisk.'+key)
   if k=='o8':
    assert stat('pim_stlb_oracle_hits')==192512 and not stat('pim_stlb_oracle_fallback')
    assert cyc==15112614
    results.append(dict.fromkeys(results[0],''))
    results[-1].update(arm=k,cycles=cyc,throughput_pct=round((15979915/cyc-1)*100,6))
    continue
   assert rec['status']=='verified' and p['PREDICTOR']=='dp' and not any(p[x] for x in ['SBFP','PLT','L1_COMPRESSION'])
   item=dict(arm=k,cycles=cyc,throughput_pct=round((15979915/cyc-1)*100,6))
   for name in ('m_gt_zero_stlb_misses','m_zero_stlb_misses','spp_late_mgt0','spp_late_m0','spp_hits_mgt0','spp_hits_m0','spp_started','spp_hits','spp_late_in_flight','spp_late_slot_cycles','stlb_mshr_full_cycles','demand_retries','leaf_reads','pte_reads','pwq_alloc_stall_cycles','spp_unfilled'):
    item[name]=stat(name)
   if k=='h8':
    assert item['m_gt_zero_stlb_misses']==90927 and cyc==15979915
   else:
    assert rec['elf']==read(d.parent/'build-bp/build-result.json')['binary_sha256']
    assert not p['BP_IDEAL'] and not p['WARM_DEPTH'] and not stat('bp_sent') and not stat('bp_ideal')
    r=read(d/'result.json')
    assert all(r[n]==v for n,v in item.items() if n not in ('arm','throughput_pct'))
    if k=='npp':
     assert p['NPP_OFFSET']==3584
     assert r['events']['b']==1540096 and not r['events'].get('S')
     assert r['npp']['inner_started']==r['npp']['inner_timely']
    else:assert p['SW_LEAD']==8 and p['SW_MODE']==1
    group=read(tmp/'npp/row-comparison.json')[k]
    for row in group:
     assert row['h8']==row['still']+row['eliminated'] and row['after']==row['still']+row['introduced']
     rows.append(dict(arm=k,**row))
    for col,ref in [('h8',results[0]),('after',item)]:
     assert sum(row[col] for row in group if row['m'])==ref['m_gt_zero_stlb_misses']
     assert sum(row[col] for row in group if not row['m'])==ref['m_zero_stlb_misses']
   results.append(item)
  table('summary.csv',results);table('by-row.csv',rows)
  print('Mixtral controls, two paired full layers and five small samples verified')
if __name__=='__main__':verify(Path(sys.argv[1]),'--save' in sys.argv)
