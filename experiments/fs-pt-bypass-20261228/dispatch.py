"""Run eight full-layer checkpoints serially, stopping on failure. Never re-run a finished job."""
from build import OUT,save,headroom,sha
from analyze import read
from pathlib import Path
import subprocess as sp,os,time,fcntl,sys,shutil

HERE=Path(__file__).resolve().parent
def ready():
    return (int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines()
                     if l.startswith('MemAvailable:'))) >= 42*2**20 and
            sp.run(['pgrep','-x','gem5.opt'],stdout=sp.DEVNULL).returncode==1 and headroom())
def step(k,a):
    ident=k+'-'+a
    out=OUT/ident
    if out.exists():
        r=read(out/'receipt.json')
        assert r['status']=='verified' and r['elf']==digest and read(out/'result.json')['cycles']>0
        return read(out/'result.json')
    for _ in range(120):
        if ready():break
        time.sleep(10)
    else:raise RuntimeError('Insufficient memory or server still busy')
    print('Starting',ident,time.time(),flush=True)
    cmd=['systemd-run','--user','--wait','--collect','--unit=ptbp-'+ident,'--property=CPUQuota=100%',
         '--property=MemoryMax=10G','--property=MemorySwapMax=0','--property=RuntimeMaxSec=7100',
         '--property=Nice=10','--working-directory='+str(OUT),'--property=StandardOutput=append:'+str(OUT/(ident+'.log')),
         '--property=StandardError=inherit','taskset','-c','16','python3','-Bu',str(HERE/'run.py'),k,a]
    sp.run(cmd,check=True)
    result=read(out/'result.json')
    assert read(out/'receipt.json')['status']=='verified'
    print('Verified',ident,result['cycles'],flush=True)
    return result

if __name__=='__main__':
    lock=(OUT/'batch.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    digest=sha(OUT/'build-bp/gem5.opt')
    assert read(OUT/'build-bp/build-result.json')['binary_sha256']==digest
    for a in ('control','known','oracle','all','w16','w12','stress'):
        assert read(OUT/('key-'+a)/('recheck.json' if a=='all' and (OUT/'key-all/recheck.json').exists() else 'receipt.json'))['status']=='verified'
    assert read(OUT/'key-stress/result.json')['bp_sent']>0
    for a in ('all','known','oracle'):step('qwen',a)
    c16=step('qwen','w16')['cycles']
    c12=step('qwen','w12')['cycles']
    best='12' if c12<c16 else '16'
    save(OUT/'frozen.json',dict(best=best,w16=c16,w12=c12,rule='minimum Qwen cycles; tie W16'))
    step('qwen','two'+best)
    step('moe','all')
    step('moe','w'+best)
    print('All formal results verified',flush=True)
