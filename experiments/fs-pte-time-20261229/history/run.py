"""Only the two approved file-backed 5.4 H8+DP unified-history restores."""
import sys,os,time,subprocess as sp
from build import ROOT, OUT, LAYER, HERE, sha, save, invoke, headroom
from analyze import extract, read

def run(k):
    assert __debug__ and headroom() and os.sched_getaffinity(0)=={16}
    assert sp.run(['pgrep','-x','gem5.opt'],stdout=sp.DEVNULL).returncode==1
    assert k in ('qwen','moe')
    assert not any(n.startswith('PIM_') for n in os.environ)
    base=ROOT/('fs-thp-file-bsr-20261218-v1' if k=='qwen' else 'fs-mixtral-20261221-v1')
    refroot=ROOT/'fs-mmap-pwq-20261219-clean-v1' if k=='qwen' else base
    ref=ROOT/'fs-dp-unified-20261227-v1'/k
    prior=read(ref/'receipt.json')
    orig=extract(ref,k)
    assert orig['cycles']=={'qwen':20089671,'moe':15979915}[k]
    assert prior['arm']=='H8-DP-unified' and prior['status']=='verified'
    disk=base/(k+'-disk')
    cp=base/(k+'-cp')
    image=disk/'root.ext2'
    layout=disk/'layout.json'
    payload=LAYER/'assets/layer-payload.bin' if k=='qwen' else layout
    boot=refroot/'experiments'/('fs_file.py' if k=='qwen' else 'fs_restore.py')
    kernel=ROOT/'fs-leaf-handoff-20261125-v1/assets/vmlinux-5.4.49'
    seal=read(cp/'seal.json')
    assert prior['checkpoint_sha']==seal['cpt']==sha(cp/'m5.cpt')
    assert seal['input']==read(cp/'input.json') and len(list(cp.glob('*.pmem')))==2
    assert sha(kernel)==prior['kernel'] and sha(layout)==prior['layout']==seal['layout']
    assert sha(boot)==prior['boot'] and payload.is_file()
    assert sha(boot.parent/'fs_leaf_handoff_probe.py')=='8c721b954249ad33a010df66343b933c2704a4f1e4711e747d83239d7863d929'
    assert image.stat().st_size==16*2**30 and image.stat().st_mtime_ns==read(layout)['disk_mtime']
    params=prior['params']
    assert [params[n] for n in ('DTLB_MSHRS','STLB_MSHRS','PWQ','THP','EARLY_TRANSLATE','PREDICTOR','MAX_PREFETCH_QUOTA')]==[8,16,4,1,1,'dp',16]
    assert all(params[x]==0 for x in ('SBFP','DP','SPP','PLT','STLB_ORACLE','L1_COMPRESSION','DP_LATE_ORACLE','MATRIX_L1_ORACLE'))
    binary=OUT/'build-bp/gem5.opt'
    digest=sha(binary)
    build=read(binary.parent/'build-result.json')
    assert digest==build['binary_sha256'] and build['status']=='complete'
    assert sha(ref.parent/'build-unified/gem5.opt')==prior['elf']
    dest=OUT/k
    dest.mkdir()
    r=dict(kind=k,arm='H8-DP-unified',params=params,checkpoint_sha=seal['cpt'],kernel=sha(kernel),
           boot=sha(boot),layout=sha(layout),elf=digest,reference_elf=prior['elf'],
           started=time.time(),status='running',host_cpus=[16])
    save(dest/'receipt.json',r)
    try:
        start=next(x['tick'] for x in read(ref/'fs-events.json') if x['name']=='warmup_complete')
        argv=['/usr/bin/env','PIM_TIME_BEGIN='+str(start),'PIM_FS_AUDIT_PATH='+str(dest/'events.log'),*['PIM_FS_'+n+'='+str(v) for n,v in params.items()],
              binary,'--outdir='+str(dest),boot,'--profile','P0','--workload','layer',
              '--operand-model','local','--kernel',kernel,'--disk',image,
              '--payload',payload,'--checkpoint-dir',cp]
        invoke(argv,dest/'sim.log')
        assert image.stat().st_mtime_ns==read(layout)['disk_mtime']
        status=read(dest/'fs-exit.json')
        assert status['drained'] and status['profile']=='P0'
        serial=(dest/'board.pc.com_1.device').read_text()
        assert serial==(ref/'board.pc.com_1.device').read_text()
        assert ('MIXTRAL_PASS' if k=='moe' else 'FS_QWEN32_LAYER_PASS') in serial and 'MAJOR_FAULTS' in serial
        current=extract(dest,k)
        assert current==orig,(current,orig)
        assert read(dest/'fs-events.json')==read(ref/'fs-events.json')
        assert (dest/'events.log').stat().st_size>1000000
        def walker(d):
            return [l for l in (d/'stats.txt').read_text().split('End Simulation Statistics')[0].splitlines() if 'switch.core.mmu.research_walker.' in l]
        assert walker(dest)==walker(ref)
        r.update(events_bytes=(dest/'events.log').stat().st_size,
            walker_fields=len(walker(dest)),
            reference_stats=sha(ref/'stats.txt'))
        save(dest/'pair.json',dict(uninstrumented=orig,instrumented=current,serial=serial.strip()))
        r['status']='verified'
    except BaseException as err:
        r.update(status='failed',error=repr(err))
        raise
    finally:
        r['ended']=time.time()
        save(dest/'receipt.json',r)
if __name__=='__main__':run(sys.argv[1])
