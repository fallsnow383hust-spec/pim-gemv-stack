"""Offline verification of controls, actual issue, six ideal lines and request-level tables."""
import sys,hashlib,json,io,csv,zipfile,tempfile
from pathlib import Path
from analyze import read,extract
from metrics import analysis

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(folder,write=False):
    with tempfile.TemporaryDirectory() as tmp:
        raw=Path(tmp)
        with zipfile.ZipFile(folder/'stats.zip') as z:
            for n in z.namelist():
                p=raw/n
                assert p.resolve().is_relative_to(raw.resolve())
                p.parent.mkdir(exist_ok=True,parents=True)
                p.write_bytes(z.read(n))
        for n,h in read(folder/'files.json').items():assert sha(raw/n)==h,n
        src=Path(__file__).resolve().parent
        for sub in ('','history'):
            for n,h in read(raw/sub/'scripts.json').items():assert sha(src/sub/n)==h,n
            build=read(raw/sub/'build-bp/build-result.json')
            assert build['status']=='complete'
            for n,pair in read(src/sub/'sources.json').items():
                assert build['source_sha256'][n[4:]]==pair[1]
        summaries=analysis(folder,write)
        out=[]
        modes=['w16','lossless','line0','line32','line64','line128','line192','line256']
        for k in ('key','qwen','moe'):
            small=k=='key'
            params=None
            baseline=190960 if small else {'qwen':20089671,'moe':15979915}[k]
            actual=191040 if small else {'qwen':19931635,'moe':15788300}[k]
            for mode in (['w16','lossless','line0','line128'] if small else ['h8']+modes):
                ref=mode=='h8'
                d=raw/'history'/k if ref else raw/(k+'-'+mode)
                r=read(d/'receipt.json');a=extract(d,k)
                assert r['status']=='verified' and r['host_cpus']==[16]
                assert r['elf']==read(d.parent/'build-bp/build-result.json')['binary_sha256']
                assert read(d/'fs-exit.json')['drained']
                cfg={n:v for n,v in r['params'].items() if not n.startswith('BP_') and n!='LINE_DELAY'}
                values=[cfg,r['kernel'],r['layout'],r['checkpoint_sha'],a['restore_tick'],(d/'board.pc.com_1.device').read_bytes()]
                if params is None:params=values
                assert values==params
                if ref:
                    pair=read(d/'pair.json')
                    assert pair['uninstrumented']==pair['instrumented'] and a['cycles']==baseline
                else:
                    b=read(d/'result.json')
                    assert all(a[n]==v for n,v in b.items() if n in a)
                    assert a['bp_badaddr']==0
                    if small:assert b['max_abs_delta_vs_control']<=1e-8 and a['cycles']==191040
                    if mode=='w16':assert a['cycles']==actual
                    if mode=='lossless' and not small:assert a['cycles']=={'qwen':19892579,'moe':15758711}[k]
                    if mode.startswith('line'):
                        assert r['params']['LINE_DELAY']==int(mode[4:]) and a['bp_sent']==0
                        assert r['params']['BP_IDEAL']==5
                        assert b['whole_run_pending']==0 and b['whole_run_races']==b['whole_run_won']+b['whole_run_normal']
                        a.update({n:v for n,v in b.items() if n.startswith('whole_run_')})
                if not small and mode in ('w16','lossless'):
                    s=summaries[k+'-'+mode]
                    assert a['bp_sent']==s['sent']
                    assert a['leaf_reads']==read(folder/'joined'/(k+'-'+mode)/'audit.json')['events']['L']
                a.update(workload=k,mode=mode,throughput_pct=100*(baseline/a['cycles']-1),
                         vs_w16_pct=100*(actual/a['cycles']-1),vs_w16_saved=actual-a['cycles'])
                out.append(a)
        fields=['workload','mode','cycles','throughput_pct','vs_w16_pct','vs_w16_saved']
        fields+=sorted(set().union(*(r.keys() for r in out))-set(fields))
        s=io.StringIO()
        w=csv.DictWriter(s,fieldnames=fields,lineterminator='\n')
        w.writeheader();w.writerows(out)
        if write:(folder/'results.csv').write_bytes(s.getvalue().encode())
        else:assert (folder/'results.csv').read_text()==s.getvalue()
        print('PASS',len(out),'runs including 4 smoke checks and 2 controls')
if __name__=='__main__':verify(Path(sys.argv[1]),'--save' in sys.argv)
