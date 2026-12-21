"""Local-only read-only file fault probes. No sysctl changes or global cache drops."""
from pathlib import Path
import ctypes as c, os, time, hashlib, random, subprocess as sp, shutil, json, re, resource, tempfile, collections
out=Path(__file__).resolve().parent
src=out.parent/'fs-mixtral-20261221-v1'
meta=json.loads((src/'packed.json').read_bytes())
N=meta['bytes']
P=4096
H=512*P
G=1<<30
assert __debug__ and N==2902540288 and os.sysconf('SC_PAGESIZE')==P
lib=c.CDLL(None,use_errno=True)
lib.mmap.restype=c.c_void_p
lib.mmap.argtypes=[c.c_void_p,c.c_size_t,c.c_int,c.c_int,c.c_int,c.c_long]
lib.munmap.argtypes=[c.c_void_p,c.c_size_t]
lib.mincore.argtypes=[c.c_void_p,c.c_size_t,c.c_void_p]
lib.madvise.argtypes=[c.c_void_p,c.c_size_t,c.c_int]
def require(b):
    if not b:raise OSError(c.get_errno(),os.strerror(c.get_errno()))
def mapit(fd,n,offset,addr=0):
    p=lib.mmap(addr,n,1,2|(0x100000 if addr else 0),fd,offset)
    require(p!=c.c_void_p(-1).value)
    assert not addr or p==addr
    return p
def unmap(p,n):require(lib.munmap(p,n)==0)
def resident(fd):
    q=mapit(fd,N,0)
    try:
        b=(c.c_ubyte*(N//P))()
        require(lib.mincore(q,N,b)==0)
        return bytes(b).translate(bytes(i&1 for i in range(256)))
    finally:unmap(q,N)
def smaps(p):
    blocks=re.split(r'(?m)(?=^[a-f0-9]+-[a-f0-9]+ )',Path('/proc/self/smaps').read_text())
    block,=[b for b in blocks if b.startswith(f'{p:x}-')]
    vals={k:int(v) for k,v in re.findall(r'(?m)^(\w+):\s+(\d+)',block)}
    assert 'FilePmdMapped' in vals and 'Rss' in vals
    return {k:vals[k] for k in ('Size','Rss','KernelPageSize','MMUPageSize','FilePmdMapped','THPeligible','AnonHugePages')},block.split('\n',1)[1].strip()
def run(tag,off=0,addr=0,block=0,seed=0,cold=False,no_ra=False,jump=False):
    with file.open('rb') as f:
        fd=f.fileno()
        if cold:
            for _ in range(5):
                os.posix_fadvise(fd,0,N,os.POSIX_FADV_DONTNEED)
                if resident(fd).count(1)==0:break
                time.sleep(.4)
        before=resident(fd).count(1)
        assert not cold or before==0,(tag,before)
        n=N-off
        p=mapit(fd,n,off,addr)
        try:
            if no_ra:
                os.posix_fadvise(fd,0,0,os.POSIX_FADV_RANDOM)
                require(lib.madvise(p,n,1)==0)
            if block:
                rng=random.Random(seed)
                regions=rng.sample(range(1,N//H),512)
                offsets=[i*512+rng.randrange(512//block)*block for i in regions]
                pages=(v+j-off//P for v in offsets for j in range(block))
            elif jump:
                nb=(n//P+127)//128
                pages=(j for i in range(nb) for j in range((i*127%nb)*128,min(n//P,(i*127%nb+1)*128)))
            else:pages=range(n//P)
            a=resource.getrusage(0)
            checksum=sum(c.c_ubyte.from_address(p+i*P).value for i in pages)
            z=resource.getrusage(0)
            vals,raw=smaps(p)
            assert vals['Size']==n//1024 and vals['Rss']>0
            after=resident(fd)
            item=dict(name=tag,off=off,va_mod_2m=p%H,delta_mod_2m=(p-off)%H,cold=cold,random_hint=no_ra,
                      block_kib=block*4,seed=seed,requested_pages=512*block if block else n//P,
                      before=before,after=after.count(1),fields=vals,smaps=raw,checksum=checksum,
                      minor=z.ru_minflt-a.ru_minflt,major=z.ru_majflt-a.ru_majflt,
                      pmd_pct_rss=100*vals['FilePmdMapped']/vals['Rss'],
                      pmd_pct_vma=100*vals['FilePmdMapped']/vals['Size'])
            if block:
                item['touched_region_cached_4k_hist']=dict(collections.Counter(after[r*512:(r+1)*512].count(1) for r in regions))
                assert all(after[i:i+block].count(1)==block for i in offsets)
            report['cases'].append(item)
            print(tag,seed,before,item['after'],item['delta_mod_2m'],vals['Rss'],vals['FilePmdMapped'],round(item['pmd_pct_rss'],5),flush=True)
        finally:unmap(p,n)
def sysinfo():
    t=Path('/sys/kernel/mm/transparent_hugepage')
    return dict(thp={str(f.relative_to(t)):f.read_text().strip() for f in [*t.glob('hugepages-*/enabled'),*t.glob('hugepages-*/shmem_enabled'),*t.glob('khugepaged/defrag'),*(x for x in t.iterdir() if x.is_file())]},buddy=Path('/proc/buddyinfo').read_text(),free=shutil.disk_usage(out).free,mem=next(l for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))
report=dict(kernel=os.uname().release,start=time.strftime('%F %T'),before=sysinfo(),cases=[],mount=sp.check_output(['findmnt','-n','-o','FSTYPE,OPTIONS','-T',out],text=True).strip())
report['config']=[l for l in Path('/boot/config-'+os.uname().release).read_text().splitlines() if 'READ_ONLY_THP_FOR_FS' in l or 'CONFIG_TRANSPARENT_HUGEPAGE' in l]
assert report['mount'].startswith('ext4') and report['before']['free']>36*G and int(report['before']['mem'].split()[1])>37*(1<<20)
try:
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        file=Path(tmp)/'real.bf16'
        h=hashlib.sha256()
        with file.open('xb') as w, sp.Popen(['/usr/sbin/debugfs','-R','cat /weights.bf16',src/'moe-disk/root.ext2'],stdout=sp.PIPE) as child:
            os.posix_fallocate(w.fileno(),0,N)
            while b:=child.stdout.read(8<<20):
                h.update(b)
                w.write(b)
            assert child.wait()==0 and w.tell()==N and h.hexdigest()==meta['sha256']
            report['sha256']=h.hexdigest()
            w.flush()
            os.fsync(w.fileno())
            os.fchmod(w.fileno(),0o400)
            run('hot_seq')
            run('hot_jump',jump=True)
        report['extents']=sp.getoutput('filefrag '+str(file)).split(':')[-1].strip()
        A=0x500000000000
        report['read_ahead_kb']=Path('/sys/block/nvme0n1/queue/read_ahead_kb').read_text().strip()
        run('post_write_auto')
        run('post_write_sparse',block=1,seed=211,no_ra=True)
        for seed in [211,212,213]:
            run('cold_demand_seq_auto',seed=seed,cold=True)
            run('hot_demand_seq_auto',seed=seed)
            run('hot_demand_sparse',block=1,seed=seed,no_ra=True)
            run('hot_demand_jump',seed=seed,jump=True)
            with file.open('rb') as f:
                os.posix_fadvise(f.fileno(),0,N,os.POSIX_FADV_DONTNEED)
                assert not resident(f.fileno()).count(1)
                count=0
                while data:=f.read(1<<20):count+=len(data)
                assert count==N
            run('post_read_seq',seed=seed)
            run('post_read_off4',off=P,seed=seed)
            run('cold_random_default',block=32,seed=seed,cold=True)
        report['complete']=True
finally:
    report.update(after=sysinfo(),finished=time.strftime('%F %T'),removed=not file.exists())
    (out/'probes.json').write_text(json.dumps(report,indent=2)+'\n')
