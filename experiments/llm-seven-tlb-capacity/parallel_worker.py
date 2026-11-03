"""Two disjoint CPU pairs, one gzip input, two bounded service cgroups."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time

import build
import jobs
from geometry import GEOMETRIES
from worker import receive_trace, reply

ROOT = Path(__file__).resolve().parent
OLD = Path('/dev/shm/pim-llm-seven-capacity-20261103-v1')
PAIRS = ((11,10),(15,14))
SLICE = ROOT.name.replace('-','')+'.slice'


def disk_guard(extra=0):
    avail = int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024
    files = {p.stat().st_ino:p.stat().st_size for d in (ROOT,OLD) if d.exists()
             for p in d.rglob('*') if not p.is_symlink() and p.is_file()}
    assert sum(files.values()) + extra < 512*2**20 and avail - extra >= 32*2**30


def run_one(lane,unit,tag):
    producer,sim = PAIRS[lane]
    jobs.ROOT = ROOT/f'lane{lane}'
    cg = Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')
    assert int((cg/'memory.max').read_text()) == 5*2**30
    assert int((cg.parent/'memory.max').read_text()) == 7424*2**20
    assert (cg.parent/'memory.swap.max').read_text().strip()=='0'
    assert os.sched_getaffinity(0) == {producer,sim}
    jobs.run_case(jobs.read(ROOT/'manifest.json'),unit,4,'off','stock',tag,overrides={'distance':4},
                  tlb_entries=GEOMETRIES[tag],producer_cpu=producer,simulator_cpu=sim)


def service(lane,unit,tag):
    name = f'{ROOT.name}-{unit.replace("_","-")}-{tag}'
    producer,sim = PAIRS[lane]
    args = ['systemd-run','--user','--unit='+name,'--slice='+SLICE,'--quiet','--wait','--pipe','--collect',
            '-p','MemoryMax=5G','-p','MemorySwapMax=0','-p','LimitAS=12G','-p','Nice=15',
            '-p','RuntimeMaxSec=1900','-p',f'AllowedCPUs={producer},{sim}','taskset','-c',f'{producer},{sim}',
            'python3','-Bu',str(Path(__file__).resolve()),
            str(lane),unit,tag]
    subprocess.run(args,stdin=subprocess.DEVNULL,stdout=sys.stderr,stderr=sys.stderr,check=True,timeout=1950)
    payload = io.BytesIO()
    case = ROOT/f'lane{lane}'/'runs'/f'{tag}-{unit}-4-off'
    with tarfile.open(fileobj=payload,mode='w:gz') as tar:
        for path in sorted(case.iterdir()):
            tar.add(path,arcname=path.name,recursive=False)
    return dict(unit=unit,tag=tag,lane=lane,blob=base64.b64encode(payload.getvalue()).decode())


def wait_for_layout(unit,tag,work):
    service_name=f'{ROOT.name}-{unit.replace("_","-")}-{tag}.service'
    until=time.monotonic()+100
    stable=0
    while time.monotonic()<until:
        if work.done():
            work.result()
            return {'first_finished':True}
        path=subprocess.run(['systemctl','--user','show',service_name,'-p','ControlGroup','--value'],
                            capture_output=True,text=True).stdout.strip()
        if path:
            cg=Path('/sys/fs/cgroup')/path.lstrip('/')
            try:
                peak=int((cg/'memory.peak').read_text())
                current=int((cg/'memory.current').read_text())
            except FileNotFoundError:
                continue
            stable=stable+1 if peak>(3500 if unit.startswith('qwen7b') else 850)*2**20 and 0<current<2540*2**20 else 0
            if stable>=4:
                return {'first_peak':peak,'first_current':current,'slice_cap':int((cg.parent/'memory.max').read_text())}
        time.sleep(.7)
    raise RuntimeError('First layout did not settle within 100 seconds')


def process_units():
    m = jobs.read(ROOT/'manifest.json')
    for name,h in m['files'].items():
        assert build.sha(ROOT/name)==h,name
    stock = OLD/'stock'
    if stock.exists():
        assert build.sha(stock)==m['stock']
        (ROOT/'stock').symlink_to(stock)
    else:
        raise RuntimeError('verified stock binary unavailable')
    for lane in range(2):
        folder=ROOT/f'lane{lane}'
        folder.mkdir()
        for name in ('stock','qwen7b-config.json','smollm17-config.json','source-mmu.cfg'):
            (folder/name).symlink_to(ROOT/name)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for unit in m['order']:
            spec=m['cases'][unit]
            name=spec['file']
            original=OLD/name
            staged=ROOT/name
            if original.is_file():
                assert original.stat().st_size == spec['bytes']
                with original.open('rb') as source:
                    assert hashlib.file_digest(source,'sha256').hexdigest()==spec['sha256']
                staged.symlink_to(original)
                disk_guard()
                reply('input',unit=unit,upload=False)
            else:
                disk_guard(spec['bytes'])
                reply('input',unit=unit,upload=True)
                assert receive_trace(sys.stdin.buffer,spec)==staged
            for lane in range(2):
                (ROOT/f'lane{lane}'/name).symlink_to(staged)
            tags=[k for k in GEOMETRIES if k!='base']
            for i in range(0,len(tags),2):
                disk_guard()
                first=pool.submit(service,0,unit,tags[i])
                reply('pair',unit=unit,tags=tags[i:i+2],resource=wait_for_layout(unit,tags[i],first))
                pair=[first,pool.submit(service,1,unit,tags[i+1])]
                for work in pair:
                    result=work.result()
                    reply('case',**result)
                    assert sys.stdin.buffer.readline().decode().strip()==result['tag']
            for lane in range(2):
                (ROOT/f'lane{lane}'/name).unlink()
            if staged.is_symlink():
                assert staged.resolve()==original and original.parent==OLD and not original.is_symlink()
                original.unlink()
            staged.unlink()
    reply('done')


def main():
    holder=ROOT.name+'-hold.service'
    subprocess.run(['systemd-run','--user','--collect','--quiet','--unit='+holder,'--slice='+SLICE,
                    '-p','MemoryMax=8M','-p','MemorySwapMax=0','sleep','36000'],check=True)
    try:
        subprocess.run(['systemctl','--user','set-property','--runtime',SLICE,'MemoryMax=7424M','MemorySwapMax=0'],check=True)
        process_units()
    finally:
        subprocess.run(['systemctl','--user','stop',holder],check=True)


if __name__=='__main__':
    if len(sys.argv)==4:
        run_one(int(sys.argv[1]),sys.argv[2],sys.argv[3])
    else:
        main()
