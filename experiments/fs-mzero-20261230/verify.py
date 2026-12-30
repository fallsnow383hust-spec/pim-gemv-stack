"""Verify raw ROI stats, controls and attribution summaries offline. Python 3.11+."""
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
        for path,checksum in read(tmp/'scripts.json').items():assert sha(here/path)==checksum
        build=read(tmp/'build-bp/build-result.json')
        assert build['status']=='complete'
        for path,(_,h) in read(here/'sources.json').items():
            assert build['source_sha256'][path[4:]]==h
        geo=read(tmp/'geometry.json')
        base=read(tmp/'moe-npp/receipt.json')
        for i in (1,2,3):
            d=tmp/f'key-m{i}'
            rec=read(d/'receipt.json');r=read(d/'result.json')
            assert rec['status']=='verified' and rec['elf']==build['binary_sha256']
            assert rec['params']['MZERO_ARM']==i
            assert r['max_abs_delta_vs_control']<=1e-8 and not r['dmaReadTxs'] and not r['dmaWriteTxs']
            assert r['audit']['first_vpns']==1024 and r['audit']['stripes']==8
            assert r['bp_ideal']==(r['audit']['eligible'] if i&1 else 0)
        results=[];attrib=[]
        for i,label in enumerate(('npp','m1','m2','m3')):
            d=tmp/('moe-'+label);rec=read(d/'receipt.json');p=rec['params']
            assert all(rec[key]==base[key] for key in ('layout','kernel','checkpoint_sha'))
            assert rec['status']=='verified' and read(d/'fs-exit.json')['drained']
            assert p.get('MZERO_ARM',0)==i
            assert {k:v for k,v in p.items() if k!='MZERO_ARM'}==base['params']
            assert [p[x] for x in ('THP','EARLY_TRANSLATE','DTLB_MSHRS','STLB_MSHRS','PWQ','PREDICTOR','NPP_OFFSET')]==[1,1,8,16,4,'dp',3584]
            assert not any(p[x] for x in ['SBFP','PLT','L1_COMPRESSION','STLB_ORACLE','BP_IDEAL','WARM_DEPTH'])
            assert rec['elf']==(build['binary_sha256'] if i else '46b82287a8de762f2541fc6e2b329a0a4260a04c55bd9f8939eec16eee3eed0d')
            assert (d/'board.pc.com_1.device').read_bytes()==(tmp/'moe-npp/board.pc.com_1.device').read_bytes()
            assert 'PASS' in (d/'board.pc.com_1.device').read_text()
            txt=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
            vals={k:int(v) for k,v in re.findall(r'^(\S+)\s+(\d+)\s',txt,re.M)}
            def stat(key):return vals['board.processor.switch.core.mmu.research_walker.'+key]
            ticks={a['name']:a['tick'] for a in read(d/'fs-events.json')}
            cyc=vals['board.processor.switch.core.numCycles']
            assert 286*cyc==ticks['measurement_complete']-ticks['warmup_complete']==vals['simTicks']
            assert read(d/'fs-events.json')[:3]==read(tmp/'moe-npp/fs-events.json')[:3]
            assert stat('matrix_4k')==12320768 and not stat('matrix_2m')
            for key in ('dmaReadTxs','dmaWriteTxs','dmaReadBytes','dmaWriteBytes'):
                assert not vals['board.pc.south_bridge.ide.disks.IdeDisk.'+key]
            r=read(d/'result.json'); block=r if i else read(tmp/'baseline.json')
            a=block['audit']
            assert r['cycles']==cyc and r['retired']==385024 and r['events']['b']==1540096
            assert a['first_vpns']==75776 and a['stripes']==592
            assert block['target_sha']==geo['moe.targets']['sha256'] and block['range_sha']==geo['moe.ranges']['sha256']
            assert a.get('ideal',0)==stat('bp_ideal')==(a['eligible'] if i&1 else 0)
            assert a.get('suppressed',0)==stat('bp_consumed')==sum(a.get('blocked_pim'+str(j),0) for j in range(1,5))
            assert bool(stat('bp_consumed'))==bool(i&2)
            if i&2:assert not a.get('out_queued',0) and not a.get('nextzero_queued',0)
            assert sum(block['m0_leaf_hist'].values())==a['eligible']
            assert block['m0_leaf_avg']==sum(int(n)*v for n,v in block['m0_leaf_hist'].items())/a['eligible']
            if not i:assert cyc==15869483
            item=dict(arm=label,cycles=cyc,saved_cycles=15869483-cyc,throughput_pct=round((15869483/cyc-1)*100,6))
            for n in ('m_zero_stlb_misses m_gt_zero_stlb_misses spp_hits_m0 spp_late_m0 spp_hits_mgt0 spp_late_mgt0 '
                      'spp_started spp_hits spp_late_slot_cycles stlb_mshr_full_cycles pwq_alloc_stall_cycles demand_retries '
                      'pte_reads leaf_reads bp_ideal bp_ideal_spec bp_ideal_demand bp_ideal_return bp_consumed').split():
                item[n]=stat(n)
                assert item[n]==r[n]
            item.update(m0_leaf_avg=round(block['m0_leaf_avg'],4),m0_leaf_reads=a['eligible'])
            results.append(item)
            row=dict(arm=label)
            for n in ('outside_raw suppressed suppressed_next suppressed_next_zero blocked_pim1 blocked_pim2 blocked_pim3 blocked_pim4 '
                      'nextzero_queued nextzero_started nextzero_hit nextzero_late out_started out_hit out_late in_started in_hit in_late npp_started npp_hit npp_late').split():
                row[n]=a.get(n,0)
            assert sum(row[p+'_started'] for p in ('nextzero','out','in','npp'))==item['spp_started']
            for prefix in ('dp','tail','inner'):
                row[prefix+'_first_timely']=sum(v.get(prefix+'_timely',0) for key,v in r['by_row'].items() if key.endswith('_m0'))
            assert sum(row[p+'_first_timely'] for p in ('dp','tail','inner'))==item['spp_hits_m0']
            if not i:
                assert a['nextzero_confirmed']==a['to_next_first_pim4']==a['nextzero_hit']==17191
                assert a['out_hit']==a['to_next_later_pim4']==28917
                assert a['in_first']+a['nextzero_confirmed']==item['spp_hits_m0']
                assert a['in_hit']+a['out_hit']+a['nextzero_hit']==r['npp']['dp_timely']
            attrib.append(row)
        table('summary.csv',results);table('stripe.csv',attrib)
        print('Mixtral NPP control, three smoke checks and three full layers verified')

if __name__=='__main__':verify(Path(sys.argv[1]),'--save' in sys.argv)
