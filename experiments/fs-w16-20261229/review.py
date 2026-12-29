"""Verify sanitized snapshots and re-derive all ratios from the first ROI."""
import csv,sys,json,re,zipfile,hashlib,configparser,tempfile
from pathlib import Path
from analyze import extract,read
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def raw_stats(d):
    s=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
    return {k:float(v) for k,v in re.findall(r'^(\S+)\s+([\d.]+)\s',s,re.M)}
def rec(d,k):
    r=extract(d,k)
    st=raw_stats(d)
    def get(n):
        return int(st.get('board.cache_hierarchy.'+n,0))
    for label,src in [('soft','cache_hierarchy.pt_base_pf'),('walker','processor.switch.core.mmu.research_walker')]:
        for level in ('l2','llc'):
            for name in ('overallAccesses','overallHits','overallMisses','overallMshrMisses'):
                r[label+'_'+level+'_'+name]=get(level+'.'+name+'::'+src)
    r['bp_l2_responses_plus_requests']=get('l2buses.pktCount_board.cache_hierarchy.pt_base_pf.port::board.cache_hierarchy.l2.cpu_side_port')
    r['l2_blocked']=get('l2.blockedCycles::no_mshrs')
    r['dram_queue_cycles']=st['board.memory.mem_ctrl.dram.avgQLat']/286
    r['q_latency']=st['board.memory.mem_ctrl.avgRdQLen']
    r['leaf_ideal_pct']=100*r.get('bp_ideal',0)/r['leaf_reads']
    r['bp_lookup_hit_pct']=100*(r.get('bp_probes',0)-r.get('bp_miss',0))/max(1,r.get('bp_probes',0))
    r['bp_send_per_consume_pct']=100*r.get('bp_sent',0)/max(1,r.get('bp_consumed',0))
    r['bp_soft_l2_miss_pct']=100*r['soft_l2_overallMisses']/max(1,r['soft_l2_overallAccesses'])
    return r
def unpack(src,dest):
    with zipfile.ZipFile(src) as z:
        for n in z.namelist():
            p=dest/n
            assert p.resolve().is_relative_to(dest.resolve())
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(z.read(n))
def verify(raw,old,refs):
    here=Path(__file__).resolve().parent
    for n,h in read(raw/'scripts.json').items():
        assert sha(here/n)==h,n
    build=read(raw/'build-bp/build-result.json')
    prev=read(old/'build-bp/build-result.json')
    assert build['status']=='complete'
    before,after=read(here/'sources.json')['src/arch/x86/pagetable_walker.cc']
    src=prev['source_sha256'].copy()
    assert src['arch/x86/pagetable_walker.cc']==before
    src['arch/x86/pagetable_walker.cc']=after
    assert src==build['source_sha256']
    rows=[]
    for k in ('key','qwen','moe'):
        ref=old/'key-control' if k=='key' else refs/k/'unified'
        baseline=rec(ref,k)
        prior=read(ref/'receipt.json')
        real=old/(k+'-w16')
        real_cycles=rec(real,k)['cycles']
        assert real_cycles=={'key':191040,'moe':15788300,'qwen':19931635}[k]
        arms=[real] if k=='key' else [ref,real,old/(k+'-all')]
        if k=='qwen':arms.append(old/'qwen-known')
        if k=='key':arms.append(raw/'key-w16')
        arms.extend([raw/(k+'-ideal'),raw/(k+'-lossless')])
        for d in arms:
            row=rec(d,k)
            r=read(d/'receipt.json')
            arm='control' if d==ref else r['arm']
            assert r['status']=='verified'
            for n in ('checkpoint_sha','layout','kernel'):assert r[n]==prior[n]
            assert row['restore_tick']==baseline['restore_tick']
            assert (d/'board.pc.com_1.device').read_bytes()==(ref/'board.pc.com_1.device').read_bytes()
            assert read(d/'fs-exit.json')['drained']
            for params in (prior['params'],r['params']):
                assert [params[n] for n in ('DTLB_MSHRS','STLB_MSHRS','PWQ','PREDICTOR','EARLY_TRANSLATE','THP')]==[8,16,4,'dp',1,1]
            assert {n:v for n,v in r['params'].items() if not n.startswith('BP_')}=={n:v for n,v in prior['params'].items() if not n.startswith('BP_')}
            if d.parent==raw:
                assert r['elf']==build['binary_sha256'] and r['boot']==sha(here/'boot.py')
                assert r['params']==dict(read(real/'receipt.json')['params'],BP_IDEAL=4 if arm=='ideal' else 0,BP_LOSSLESS=int(arm=='lossless'))
                stored=read(d/'result.json')
                assert all(row[n]==v for n,v in stored.items() if n in row)
                if k=='key':
                    assert stored['max_abs_delta_vs_control']<=1e-8
                    assert stored['committed_sha']==read(ref/'result.json')['committed_sha']
                if arm=='ideal':
                    assert row['bp_ideal']>0 and row['bp_granted']>0 and row['bp_sent']==0
                    assert abs(row['bp_ideal']-row['bp_ideal_return'])<=16
                elif arm=='lossless':
                    assert row['bp_sent']>0 and row['bp_ideal']==0
                    row['mean_queue_cycles']=row['bp_wait_sum']/row['bp_sent']
                    for n in ('sent_after_leaf','sent_after_demand','wait_ge100','sent_retry'):
                        row[n+'_pct']=100*row['bp_'+n]/row['bp_sent']
                else:
                    assert k=='key' and row['cycles']==real_cycles
                    arm='w16_replay'
            elif d!=ref:assert r['elf']==prev['binary_sha256']
            row.update(workload=k,arm=arm,vs_w16_saved=real_cycles-row['cycles'],
                       vs_w16_pct=100*(real_cycles/row['cycles']-1),
                       saved=baseline['cycles']-row['cycles'],
                       throughput_pct=100*(baseline['cycles']/row['cycles']-1),
                       reduction_pct=100*(1-row['cycles']/baseline['cycles']))
            rows.append(row)
    return rows

def main(d,save=False):
    with tempfile.TemporaryDirectory() as tmp:
        raw=Path(tmp)/'new'
        old=Path(tmp)/'old'
        refs=Path(tmp)/'refs'
        for archive,dst in [(d.parent.parent/'20261227/fs-dp-unified/stats.zip',refs),
                            (d.parent.parent/'20261228/fs-pt-bypass/stats.zip',old),(d/'stats.zip',raw)]:
            unpack(archive,dst)
        for path,digest in read(d/'files.json').items():assert sha(raw/path)==digest,path
        rows=verify(raw,old,refs)
        idx={(r['workload'],r['arm']):r for r in rows}
        assert len(idx)==len(rows)==15
        for key,r in idx.items():
            print('/'.join(key),r['cycles'],round(r['throughput_pct'],4),r.get('bp_ideal',0),r.get('bp_sent',0))
        keys=['workload','arm','cycles','saved','throughput_pct','reduction_pct']
        keys+=sorted(set().union(*(r.keys() for r in rows))-set(keys))
        import io
        s=io.StringIO()
        w=csv.DictWriter(s,fieldnames=keys,lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
        if save:(d/'results.csv').write_bytes(s.getvalue().encode())
        else:assert (d/'results.csv').read_text()==s.getvalue()
        from plot import draw
        assert (d/'w16.svg').read_text(encoding='utf8')==draw(d)
        print('PASS')
if __name__=='__main__':main(Path(sys.argv[1]),'--save' in sys.argv)
