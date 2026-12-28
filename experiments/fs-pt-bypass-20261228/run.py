"""One exclusive INPUT_READY restoration per invocation. Never overwrite receipts."""
import sys, os, time, subprocess as sp, math, struct
from build import ROOT, OUT, LAYER, HERE, sha, save, invoke, headroom
from analyze import extract, read
# ideal, PT capacity, watermark, FIFO
arms={'stress':(0,8,1,4),'control':(0,0,16,4), 'known':(1,8,16,4),'oracle':(2,0,16,4),
      'all':(3,0,16,4), 'w16':(0,8,16,4),'w12':(0,8,12,4),
      'two16':(0,2,16,4),'two12':(0,2,12,4)}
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
        if arm!='control':
            gold=(OUT/'key-control/committed.bin').read_bytes()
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
    if arm in ('known','oracle','all'):
        assert current['bp_ideal']>0 and current['bp_sent']==0
        if arm=='all':
            assert current['bp_ideal']==current['leaf_reads'],current
    if arm=='stress':
        assert current['bp_sent']>0,current
    save(d/'result.json',current)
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
    params.update(PREDICTOR='dp')
    params.update(dict(zip(('BP_IDEAL','BP_SIZE','BP_W','BP_FIFO'),arms[arm])))
    assert [params[n] for n in ('DTLB_MSHRS','STLB_MSHRS','PWQ','THP','EARLY_TRANSLATE','PREDICTOR','MAX_PREFETCH_QUOTA')]==[8,16,4,1,1,'dp',16]
    assert all(params[x]==0 for x in ('SBFP','DP','SPP','PLT','STLB_ORACLE','L1_COMPRESSION','DP_LATE_ORACLE','MATRIX_L1_ORACLE'))
    binary=OUT/'build-bp/gem5.opt'
    digest=sha(binary)
    build=read(binary.parent/'build-result.json')
    assert digest==build['binary_sha256'] and build['status']=='complete'
    if k!='key':
        assert arm not in ('control','stress')
        for label in ('control','known','oracle','all','w16','w12','stress'):
            small=read(OUT/('key-'+label)/('recheck.json' if label=='all' and (OUT/'key-all/recheck.json').exists() else 'receipt.json'))
            assert small['elf']==digest and small['status']=='verified'
    dest=OUT/(k+'-'+arm)
    dest.mkdir()
    r=dict(kind=k,arm=arm,params=params,checkpoint_sha=seal['cpt'],kernel=sha(kernel),
           boot=sha(boot),layout=sha(layout),elf=digest,reference_elf=prior.get('elf'),
           started=time.time(),status='running',host_cpus=sorted(os.sched_getaffinity(0)))
    save(dest/'receipt.json',r)
    try:
        check=['PIM_FS_BP_CHECK='+str(dest/'committed.bin')] if k=='key' else []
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
        for name in ('control','known','oracle','all','w16','w12','stress'):
            run('key',name)
    else:run(*sys.argv[1:])
