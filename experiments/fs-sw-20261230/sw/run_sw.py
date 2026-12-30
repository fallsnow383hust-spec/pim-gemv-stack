"""One exclusive INPUT_READY restoration per invocation. Never overwrite receipts."""
import sys, os, time, subprocess as sp, math, struct
from build import ROOT, OUT, LAYER, HERE, sha, save, invoke, headroom
from analyze_sw import extract, read
arms={a:(0,8,16,0) for a in ('swa','swb','swc','swd')}
smoke=arms_list=tuple(arms)
def verify(d,k,arm,ref):
    status=read(d/'fs-exit.json')
    assert status['drained'] and status['profile']=='P0'
    serial=(d/'board.pc.com_1.device').read_text()
    assert serial==(ref/'board.pc.com_1.device').read_text()
    assert 'PASS' in serial and 'MAJOR_FAULTS' in serial
    assert 'BadAddr' not in (d/'sim.log').read_text()
    current=extract(d,k)
    if k=='key':
        data=(d/'committed.bin').read_bytes()
        assert len(data)==2*5120*128
        current['committed_sha']=sha(d/'committed.bin')
        if arm in arms:
            gold=(ROOT/'fs-pt-bypass-20261228-v2/key-control/committed.bin').read_bytes()
            assert len(gold)==len(data)
            worst=0.0
            for (f,),(g,) in zip(struct.iter_unpack('<f',data),struct.iter_unpack('<f',gold)):
                assert math.isfinite(f) and math.isfinite(g)
                worst=max(worst,abs(f-g))
            assert worst<=1e-8,worst
            current['max_abs_delta_vs_control']=worst
    # A stats dump need not drain outstanding translations. Keep signed
    # residuals; compare with the 16 slots and with the post-validation dump.
    delta=current['bp_ideal']-current['bp_ideal_return']
    assert abs(delta)<=16,delta
    current['ideal_roi_residual']=delta
    import re
    text=(d/'stats.txt').read_text()
    n=lambda k: [int(v) for v in re.findall(r'research_walker\.'+k+r'\s+(\d+)\s',text)]
    current['ideal_post_residual']=n('bp_ideal')[-1]-n('bp_ideal_return')[-1]
    assert abs(current['ideal_post_residual'])<=16
    assert current['bp_ideal']==0
    if arm!='swd':assert not current['bp_probes'] and not current['bp_sent']
    elif k!='key':assert current['bp_probes'] and current['bp_sent']
    assert (d/'events.log').stat().st_size>10000
    from verify_events import gate
    current.update(gate(d,k,arm,current))
    counts=d/'race.txt'
    if counts.is_file():
        started,won,normal,hits,pending=map(int,counts.read_text().split())
        assert started==won+normal+pending or pending>0
        current.update(whole_run_races=started,whole_run_won=won,whole_run_normal=normal,whole_run_hits=hits,whole_run_pending=pending)
    if d.name!='key-swc':save(d/'result.json',current)
    return current

def run(k,arm):
    assert __debug__ and headroom() and os.sched_getaffinity(0) in ({16},{17},{18})
    assert k in ('key','qwen','moe') and arm in arms
    assert not any(n.startswith('PIM_') for n in os.environ)
    base=ROOT/{'key':'fs-mmap-pwq-20261219-v1','qwen':'fs-thp-file-bsr-20261218-v1','moe':'fs-mixtral-20261221-v1'}[k]
    ref=base/'key-b-B8' if k=='key' else ROOT/'fs-dp-unified-20261227-v1'/k
    prior=read(ref/'receipt.json')
    if k!='key':
        assert prior['arm']=='H8-DP-unified' and prior['status']=='verified'
        assert extract(ref,k)['cycles']=={'qwen':20089671,'moe':15979915}[k]
    disk=base/(k+'-disk')
    cp=base/(k+'-cp')
    image=disk/'root.ext2'
    layout=disk/'layout.json'
    payload=LAYER/'assets/layer-payload.bin' if k=='qwen' else layout
    boot=HERE/'boot.py'
    kernel=ROOT/'fs-leaf-handoff-20261125-v1/assets/vmlinux-5.4.49'
    seal=read(cp/'seal.json')
    assert prior['checkpoint_sha']==seal['cpt']==sha(cp/'m5.cpt')
    assert seal['input']==read(cp/'input.json') and len(list(cp.glob('*.pmem')))==2
    assert sha(kernel)==prior['kernel'] and sha(layout)==prior['layout']==seal['layout']
    assert image.stat().st_size==16*2**30 and image.stat().st_mtime_ns==read(layout)['disk_mtime']
    params=prior['params'].copy()
    params.update(PREDICTOR='dp', BP_LOSSLESS=int(arm=='lossless'))
    params.update(dict(zip(('BP_IDEAL','BP_SIZE','BP_W','BP_FIFO'),arms[arm])))
    assert [params[n] for n in ('DTLB_MSHRS','STLB_MSHRS','PWQ','THP','EARLY_TRANSLATE','PREDICTOR','MAX_PREFETCH_QUOTA')]==[8,16,4,1,1,'dp',16]
    assert all(params[x]==0 for x in ('SBFP','DP','SPP','PLT','STLB_ORACLE','L1_COMPRESSION','DP_LATE_ORACLE','MATRIX_L1_ORACLE'))
    params.update(LINE_DELAY=200,SW_MODE=arms_list.index(arm)+1,SW_LEAD=8,WARM_DEPTH=0)
    binary=OUT/'build-bp/gem5.opt'
    digest=sha(binary)
    build=read(binary.parent/'build-result.json')
    assert digest==build['binary_sha256'] and build['status']=='complete'
    if k!='key':
        for label in smoke:
            small=read(OUT/('key-'+label)/'receipt.json')
            assert small['elf']==digest
            if label=='swc':
                rev=read(OUT/'key-swc-review.json')
                assert small['status']=='failed' and rev['raw_sha256']==sha(OUT/'key-swc/receipt.json')
                assert rev['checks']['max_abs_delta_vs_control']<=1e-8 and rev['checks']['post_residual']==0
            else:assert small['status']=='verified'
    dest=OUT/(k+'-'+arm)
    dest.mkdir()
    r=dict(descriptor_sha=sha(OUT/(k+'.desc')),kind=k,arm=arm,params=params,checkpoint_sha=seal['cpt'],kernel=sha(kernel),
           boot=sha(boot),layout=sha(layout),elf=digest,reference_elf=prior.get('elf'),
           started=time.time(),status='running',host_cpus=sorted(os.sched_getaffinity(0)))
    save(dest/'receipt.json',r)
    try:
        check=['PIM_FS_BP_CHECK='+str(dest/'committed.bin')] if k=='key' else []
        check.append('PIM_SW_DESC='+str(OUT/(k+'.desc')))
        check.append('PIM_RACE_COUNTS='+str(dest/'race.txt'))
        check.append('PIM_LIFE_LOG='+str(dest/'events.log'))
        argv=['/usr/bin/env',*check,*['PIM_FS_'+n+'='+str(v) for n,v in params.items()],
              binary,'--outdir='+str(dest),boot,'--profile','P0','--workload','layer',
              '--operand-model','local','--kernel',kernel,'--disk',image,
              '--payload',payload,'--checkpoint-dir',cp]
        invoke(argv,dest/'sim.log')
        assert image.stat().st_mtime_ns==read(layout)['disk_mtime']
        current=verify(dest,k,arm,ref)
        assert current['restore_tick']==read(cp/'input.json')['tick']
        r['status']='verified'
        print(k,arm,current['cycles'],current['bp_sent'],current['bp_ideal'],flush=True)
    except BaseException as err:
        r.update(status='failed',error=repr(err))
        raise
    finally:
        r['ended']=time.time()
        save(dest/'receipt.json',r)
if __name__=='__main__':
    if sys.argv[1]=='gate':
        for name in smoke:run('key',name)
    else:run(*sys.argv[1:])
