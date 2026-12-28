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
def verify(raw):
    build=read(raw/'build-bp/build-result.json')
    rows=[]
    for k in ('key','qwen','moe'):
        group=sorted(raw.glob(k+'-*'))
        if not group:continue
        ref=raw/'key-control' if k=='key' else raw/k/'unified'
        base=rec(ref,k)
        prior=read(ref/'receipt.json')
        if k!='key':assert base['cycles']=={'qwen':20089671,'moe':15979915}[k]
        for d in ([ref] if k!='key' else [])+group:
            row=rec(d,k)
            receipt=read(d/'receipt.json')
            arm=receipt['arm'] if d!=ref else 'control'
            assert receipt['status']=='verified' or (k=='key' and arm=='all' and
                read(d/'recheck.json')['status']=='verified' and
                sha(d/'receipt.json')==read(d/'recheck.json')['original'])
            for x in ['checkpoint_sha','kernel','layout']:assert receipt[x]==prior[x]
            if k!='key': assert {n:v for n,v in receipt['params'].items() if not n.startswith('BP_')}==prior['params']
            if d!=ref or k=='key':
                assert receipt['elf']==build['binary_sha256']
                stored=read(d/'result.json')
                assert all(row[n]==x for n,x in stored.items() if n in row)
                assert row['bp_badaddr']==0
                if k!='key':assert row['bp_ideal']==row['bp_ideal_return']
                if k=='key' and arm=='all':assert sha(d/'stats.txt')==read(d/'recheck.json')['stats']
                if k=='key':
                    assert stored.get('max_abs_delta_vs_control',0)<=1e-8
                    assert stored['committed_sha']==read(ref/'result.json')['committed_sha']
                if arm in ('known','oracle','all'):
                    assert row['bp_sent']==row['bp_consumed']==0
                    assert 0<row['bp_ideal']<=row['leaf_reads']
                    if arm=='all':assert row['leaf_reads']==row['bp_ideal']
                    if arm=='known':assert row['bp_oracle_candidates']==row['bp_probes']-row['bp_miss']
                    if arm=='oracle':assert row['bp_oracle_candidates']==row['spp_candidates']+row['spp_queue_full']
                else:
                    assert row['bp_ideal']==0
                    assert row['bp_probes']==row['bp_miss']+row['bp_consumed']
                assert abs(row['soft_l2_overallAccesses']-row['bp_sent'])<=16
            assert (d/'board.pc.com_1.device').read_bytes()==(ref/'board.pc.com_1.device').read_bytes()
            assert read(d/'fs-exit.json')['drained']
            row.update(workload=k,arm=arm,saved=base['cycles']-row['cycles'],
                       throughput_pct=100*(base['cycles']/row['cycles']-1),
                       reduction_pct=100*(1-row['cycles']/base['cycles']))
            rows.append(row)
    return rows
def main(d,save=False):
    with tempfile.TemporaryDirectory() as tmp:
        raw=Path(tmp)
        unpack(d.parent.parent/'20261227/fs-dp-unified/stats.zip',raw)
        unpack(d/'stats.zip',raw)
        for path,digest in read(d/'files.json').items():
            assert sha(raw/path)==digest,path
        rows=verify(raw)
        idx={(r['workload'],r['arm']):r for r in rows}
        assert len(idx)==len(rows)==17
        win='12' if idx['qwen','w12']['cycles']<idx['qwen','w16']['cycles'] else '16'
        assert ('qwen','two'+win) in idx and ('moe','w'+win) in idx
        assert idx['key','stress']['bp_sent']>0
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
        print('PASS',win)
if __name__=='__main__':main(Path(sys.argv[1]),'--save' in sys.argv)
