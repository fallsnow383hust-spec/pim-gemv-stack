"""Extract the published aggregates from the two cohorts and check denominators and receipts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import csv,hashlib,zipfile,json,sys,re
from analyze import extract,read
def sha(b):return hashlib.sha256(b).hexdigest()
arms=('e1','e2','e3','e4')
def check(ev,save=False):
    here=Path(__file__).resolve().parent
    hist=ev.parent/'fs-pte-time/stats.zip'
    if not hist.exists():hist=Path('../../evidence/20261229/fs-pte-time/stats.zip')
    rows=[];groups=[];sources={}
    def output(name,ls):
        import io
        buf=io.StringIO()
        w=csv.DictWriter(buf,fieldnames=list(ls[0]),lineterminator='\n')
        w.writeheader();w.writerows(ls)
        data=buf.getvalue().encode('utf8')
        if save:(ev/name).write_bytes(data)
        assert (ev/name).read_bytes()==data,name
    with zipfile.ZipFile(ev/'stats.zip') as z,zipfile.ZipFile(hist) as old,TemporaryDirectory() as tmp:
        assert not z.testzip()
        for fn,h in json.loads(z.read('scripts.json')).items():assert sha((here/fn).read_bytes())==h,fn
        for a in z.namelist():
            assert not a.startswith('/') and '..' not in Path(a).parts
            assert 'events.log' not in a
            z.extract(a,tmp)
        tmp=Path(tmp)
        build=read(tmp/'build-bp/build-result.json')
        assert build['status']=='complete'
        for path,(before,after) in read(here/'sources.json').items():assert build['source_sha256'][path[4:]]==after
        assert read(tmp/'failed/key-e3/receipt.json')['status']=='failed'
        for a in arms:
            d=tmp/('key-'+a)
            assert read(d/'receipt.json')['status']=='verified'
            assert read(d/'result.json')['max_abs_delta_vs_control']<=1e-8
            assert extract(d,'key')['cycles']==read(d/'result.json')['cycles']
        for k in ('qwen','moe'):
            for fn in ['stats.txt','pim-roi.json','pim-warmup.json','fs-events.json','receipt.json','board.pc.com_1.device']:
                old.extract('history/'+k+'/'+fn,tmp)
            base=tmp/'history'/k
            h8=extract(base,k)
            assert h8['cycles']=={'qwen':20089671,'moe':15979915}[k]
            prior=read(base/'receipt.json')
            info=read(tmp/(k+'-base.json'))
            def add(name,v):
                for label,stats in v.items():
                    groups.append(dict(workload=k,arm=name,group=label,n=stats['n'],
                        late_sum=stats['gt0']['sum'],union=stats['gt0']['union'],
                        gt64=stats['gt64']['n'],gt64_sum=stats['gt64']['sum'],
                        gt64_union=stats['gt64']['union'],gt32_union=stats['gt32']['union'],
                        gt128_union=stats['gt128']['union']))
            if k=='qwen':add('h8',read(ev/'qref.json')['groups'])
            else:add('h8_return_only',info['ref_return_not_complete'])
            for a in ['h8',*arms]:
                d=base if a=='h8' else tmp/(k+'-'+a)
                r=extract(d,k);cfg=read(d/'receipt.json');params=cfg['params']
                assert all(cfg[n]==prior[n] for n in ('checkpoint_sha','kernel','layout'))
                assert cfg['status']=='verified'
                if a!='h8':assert read(d/'fs-exit.json')['drained']
                assert (d/'board.pc.com_1.device').read_bytes()==(base/'board.pc.com_1.device').read_bytes()
                assert [params[x] for x in ['THP','EARLY_TRANSLATE','DTLB_MSHRS','STLB_MSHRS','PWQ','PREDICTOR','PLT','SBFP','L1_COMPRESSION']]==[1,1,8,16,4,'dp',0,0,0]
                if a!='h8':
                    assert cfg['elf']==build['binary_sha256']
                    v=read(d/'result.json');t=read(d/'diagnosis.json');m=t['counts']
                    assert all(v[n]==x for n,x in r.items())
                    assert v['full_depth']==32 and v['far_depth']==(64 if a in ('e2','e4') else 0)
                    assert params['BP_SIZE']==8 and params['LINE_DELAY']==200 and not params['BP_LOSSLESS']
                    assert params['BP_IDEAL']==(5 if a in ('e1','e2') else 0)
                    assert params['WARM_DEPTH']==(64 if a in ('e2','e4') else 32)
                    assert t['cold']==info['cold']
                    assert t['groups']['all']['gt0']['sum']==v['spp_late_slot_cycles']
                    assert t['groups']['all']['n']==v['spp_late_in_flight']
                    add(a,t['groups'])
                else:
                    t={'lead':{'both':info['raw_lead']}};m={}
                    r['spp_late_slot_cycles']=int(re.search(r'research_walker\.spp_late_slot_cycles\s+(\d+)',(d/'stats.txt').read_text()).group(1))
                def avg(key):return t.get(key,{}).get('avg','')
                def cnt(n):return m.get(n,0) if a!='h8' else ''
                rows.append(dict(workload=k,arm=a,cycles=r['cycles'],gain=round(100*(h8['cycles']/r['cycles']-1),5),
                    late=r['spp_late_in_flight'],late_cycles=r['spp_late_slot_cycles'],mean_leaf=round(r['T_leaf'],3),
                    prediction_lead=t['lead']['both']['avg'],prediction_n=t['lead']['both']['n'],
                    first_warm_to_leaf=avg('all_lead'),first_warm_to_demand=avg('warm_to_query'),
                    cold=info['cold'],early=cnt('early'),far_early=cnt('far_early'),new_timely=cnt('timely'),pending=cnt('pending'),
                    residual=avg('residual'),existing=cnt('existing'),new_misses=cnt('K'),
                    warm_lines=t.get('unique_warm',''),unused=t.get('unique_unused',''),early_eviction=cnt('evicted_before_next'),
                    new_service=avg('pf_service'),dram_command_wait=avg('dram_queue'),
                    retries=r['demand_retries'],stlb_full=r['stlb_mshr_full_cycles'],l2_block=r['l2.blockedCycles::no_mshrs'],
                    dram_queue=round(r['mem_ctrl.dram.avgQLat']/286,4),sent=r.get('bp_sent',0),grants=r.get('bp_granted',0),
                    real_dropped=r.get('bp_busy',0)+r.get('bp_rejected',0)))
    output('summary.csv',rows);output('groups.csv',groups)
    print('PASS: four gates, eight formal runs, two controls and matched counts')
if __name__=='__main__':check(Path(sys.argv[1]),'--save' in sys.argv)
