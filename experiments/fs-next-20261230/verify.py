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
        base=tmp/'moe-b-H8'
        ref=read(base/'receipt.json')
        results=[];sources=[];rows=[]
        def check_np(d,arm,k):
            rec=read(d/'receipt.json')
            r=read(d/'result.json');p=rec['params'];counts=r['npp'];evs=r['events']
            assert rec['status']=='verified' and rec['elf']==build['binary_sha256']
            assert rec['boot']==sha(here/'boot.py')
            assert not p['PREDICTOR'] and p['NPP_OFFSET']==(0 if arm=='next' else 3584)
            assert not any(p[n] for n in ('DP','PLT','SPP','SBFP','STLB_ORACLE','BP_IDEAL','WARM_DEPTH'))
            assert not any(evs.get(tag,0) for tag in 'OPZSG')
            assert r['pf_distance']==r['bp_sent']==r['bp_ideal']==0
            assert evs['p']==r['spp_edges'] and evs['A']==r['spp_started']>0
            assert evs['N']==r['spp_candidates'] and not counts.get('dp_queued',0)
            assert not r['dmaReadTxs'] and not r['dmaWriteTxs']
            assert evs.get('T',0)==r['demand_retries']
            if k=='key':
                assert r['retired']==5120 and r['max_abs_delta_vs_control']<=1e-8
                return
            assert r['retired']==385024 and evs['b']==(12320768 if arm=='next' else 1540096)
            for group in ('inner','tail'):
                v=dict(arm=arm,origin=group)
                for name in ('qualifying','tracked','busy','selected','queued','started','timely','late'):
                    v[name]=counts.get(group+'_'+name,0)
                v['lead_p50']=r['timely_lead_p50'].get(group,'')
                sources.append(v)
            assert sum(v['started'] for v in sources[-2:])==evs['A']
            assert sum(v['timely'] for v in sources[-2:])==r['spp_hits']
            assert sum(v['late'] for v in sources[-2:])==r['spp_late_in_flight']
            for group,counters in sorted(r['by_row'].items()):
                v=dict(arm=arm,group=group)
                for name in ('miss','timely','inner_timely','tail_timely','inner_late','tail_late'):
                    v[name]=counters.get(name,0)
                rows.append(v)
        for arm in ('next','tail'):check_np(tmp/('key-'+arm),arm,'key')
        for label in ('b-H8','next','tail'):
            d=tmp/('moe-'+label)
            rec=read(d/'receipt.json');p=rec['params']
            assert all(rec[n]==ref[n] for n in ('kernel','checkpoint_sha','layout'))
            assert all(p[n]==v for n,v in ref['params'].items())
            assert [p[n] for n in ('DTLB_MSHRS','STLB_MSHRS','PWQ','THP','EARLY_TRANSLATE')]==[8,16,4,1,1]
            assert not any(p[n] for n in ('DP','PREDICTOR','SPP','PLT','SBFP','STLB_ORACLE','L1_COMPRESSION'))
            flags=read(d/'fs-exit.json')
            assert flags['drained'] and flags['profile']=='P0' and flags['operand_model']=='local'
            assert (d/'board.pc.com_1.device').read_bytes()==(base/'board.pc.com_1.device').read_bytes()
            assert 'PASS' in (d/'board.pc.com_1.device').read_text()
            txt=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
            vals={k:int(v) for k,v in re.findall(r'^(\S+)\s+(\d+)\s',txt,re.M)}
            def stat(key):return vals['board.processor.switch.core.mmu.research_walker.'+key]
            ticks={a['name']:a['tick'] for a in read(d/'fs-events.json')}
            cyc=vals['board.processor.switch.core.numCycles']
            assert 286*cyc==ticks['measurement_complete']-ticks['warmup_complete']==vals['simTicks']
            assert read(d/'fs-events.json')[:2]==read(base/'fs-events.json')[:2]
            assert ticks['measurement_complete']<ticks['numeric_check_complete']
            assert stat('matrix_4k')==12320768 and not stat('matrix_2m') and stat('leaf_handoff_successes')
            warm=read(d/'pim-warmup.json');final=read(d/'pim-roi.json')
            assert final['retired']-warm['retired']==385024
            assert warm['retired']==read(base/'pim-warmup.json')['retired']
            for key in ('dmaReadTxs','dmaWriteTxs','dmaReadBytes','dmaWriteBytes'):
                assert not vals['board.pc.south_bridge.ide.disks.IdeDisk.'+key]
            row=dict(arm='H8' if d==base else label,cycles=cyc,saved_cycles=17040728-cyc,throughput_pct=round((17040728/cyc-1)*100,6))
            for name in ('m_zero_stlb_misses m_gt_zero_stlb_misses spp_started spp_hits spp_late_in_flight '
                         'stlb_mshr_full_cycles pwq_alloc_stall_cycles demand_retries pte_reads leaf_reads').split():
                row[name]=stat(name)
            for name in ('demand_retries_with_pf','matrix_retries','spp_queue_full','spp_queue_dropped'):
                row[name]=stat(name)
            if d==base:
                assert cyc==17040728 and not row['spp_started'] and rec['status']=='exited'
                assert stat('m_zero_stlb_misses')==75776 and stat('m_gt_zero_stlb_misses')==116736
            else:
                check_np(d,label,'moe')
                r=read(d/'result.json')
                assert all(r[n]==v for n,v in row.items() if n not in ('arm','saved_cycles','throughput_pct','demand_retries_with_pf','matrix_retries'))
                assert r['spp_hits_mgt0']+stat('m_gt_zero_stlb_misses')==116736
                assert r['spp_hits_m0']+stat('m_zero_stlb_misses')==75776
            results.append(row)
        line_rows=[]
        for arm,v in read(tmp/'line-check.json').items():
            row=next(r for r in results if r['arm']==arm)
            n=v['first_row_missed']
            assert v['stripes']==592 and n==row['m_zero_stlb_misses']
            assert v['retries']==row['demand_retries']
            assert v['q_to_return_ticks']==v['q_to_leaf_ticks']+v['leaf_ticks']
            assert v['earlier_pf_return']<=v['prior_pf_same_line']<=n
            assert v['pf_led_demand_lines']<=v['demand_lines']
            assert v['first_row_span_ticks']+v['remaining_ticks']+v['other_ticks']==row['cycles']*286
            line_rows.append(dict(arm=arm,first_row_missed=n,prior_pf_same_line=v['prior_pf_same_line'],
                earlier_pf_return=v['earlier_pf_return'],demand_lines=v['demand_lines'],
                pf_led_lines=v['pf_led_demand_lines'],q_to_leaf=round(v['q_to_leaf_ticks']/286/n,4),
                leaf=round(v['leaf_ticks']/286/n,4),q_to_return=round(v['q_to_return_ticks']/286/n,4),
                first_row_span=v['first_row_span_ticks']//286,remaining=v['remaining_ticks']//286,
                other=v['other_ticks']//286))
        table('first-row.csv',line_rows)
        table('summary.csv',results);table('origin.csv',sources);table('by-row.csv',rows)
        print('Matched H8, two smoke checks and two standalone Next Page layers verified')
if __name__=='__main__':verify(Path(sys.argv[1]),'--save' in sys.argv)
