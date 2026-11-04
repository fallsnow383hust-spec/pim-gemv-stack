import ctypes, hashlib, json, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, 'C:/pim_gemv/experiments/qwen32b-replay')
import prepare_finalcase as p
import finalcase_contract as c
k=ctypes.windll.kernel32;k.GetCurrentProcess.restype=ctypes.c_void_p
k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
assert k.SetProcessAffinityMask(k.GetCurrentProcess(),1<<2)
r=p.OUT; d=c.read_small(r/'deployment-receipt.json'); names=list(d['small_sha256'])
code='''import hashlib,json,pathlib,os,subprocess
r=pathlib.Path(%r); names=%r
sha={}
for n in names:
 f=r/n; assert f.stat().st_size<8*1024**2;sha[n]=hashlib.sha256(f.read_bytes()).hexdigest()
assert (r/'experiment').stat().st_size<32*1024**2
binary=hashlib.sha256((r/'experiment').read_bytes()).hexdigest()
walkers={}
for folder in %r:
 root=pathlib.Path(folder)
 for j in json.loads((root/'jobs.json').read_text()):
  f=root/'runs'/j['name']/'walk-events.bin'
  if f.exists():walkers[str(f)]=f.stat().st_size
v=os.statvfs(r)
unit=subprocess.check_output(['systemctl','show',%r,'-p','LoadState','-p','ActiveState','-p','MainPID'],text=True)
print(json.dumps(dict(sha256=sha,binary_sha256=binary,walkers=walkers,unit=unit,
 available=next(int(x.split()[1])*1024 for x in pathlib.Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')),
 disk_free=v.f_bavail*v.f_frsize,once=(r/'controller.once').exists(),failure=(r/'failure.json').exists())))
'''%(c.NEW_ROOT,names,[c.ORIGINAL_ROOT,c.OLD_ROOT],c.NEW_UNIT)
proc=subprocess.run(p.SSH+['python3 -B -'],input=code.encode(),capture_output=True,timeout=35,creationflags=p.NO_WINDOW)
assert proc.returncode==0,proc.stderr.decode()
s=json.loads(proc.stdout); assert s['sha256']==d['small_sha256'] and s['binary_sha256']==c.BINARY_SHA
local_sha={n:c.small_sha(r/n) for n in names if (r/n).exists()}
assert all(s['sha256'][n]==value for n,value in local_sha.items())
old=c.read_small(p.OLD_OUT/'deployment-receipt.json')['small_sha256']
assert all(s['sha256'][n]==old[n] for n in ['gate-verification.json','build.json','validate_case.py'])
assert 'LoadState=not-found' in s['unit'] and 'MainPID=0' in s['unit'] and not s['once'] and not s['failure']
assert min(s['available'],s['disk_free'])>=32*c.GIB
local_walkers={}
for root in [p.ROOT/'reports/qwen32b-replay-20261104',p.OLD_OUT]:
 for j in c.read_small(root/'jobs.json'):
  f=root/'accepted'/j['name']/'walk-events.bin'
  if f.exists():local_walkers[str(f)]=f.stat().st_size
# Original partial is retained remotely only; its actual stat is included above.
assert any('/qwen32b-replay-20261104-v1/runs/layer-011-warm4/' in n and v==15867904 for n,v in s['walkers'].items())
charge=6573679297+sum(s['walkers'].values())+sum(local_walkers.values())+2*(128<<20)+(256<<20)
assert charge<8*c.GIB
windows=c.windows_snapshot();assert not windows['processes']
c.save(r/'deployment-independent-check.json',dict(status='passed',at=time.time(),server=s,local_sha256=local_sha,windows=windows))
c.save(r/'storage-budget-start.json',dict(status='passed',at=time.time(),retained_input_receipt_bytes=6573679297,
 server_old_walkers=s['walkers'],local_old_walkers=local_walkers,new_server_and_local_walker_allowance_bytes=2*(128<<20),
 reserve_bytes=256<<20,total_charge_bytes=charge,limit_bytes=8*c.GIB,no_old_trace_or_model_read=True))
print(json.dumps(dict(status='passed',small_files=len(names),available_gib=s['available']/c.GIB,disk_free_gib=s['disk_free']/c.GIB,budget_bytes=charge)))
