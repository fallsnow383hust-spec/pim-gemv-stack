import hashlib, json, os, subprocess, sys, tarfile
from pathlib import Path
sys.path.insert(0,'C:/pim_gemv/experiments/four-route-resume-20261108')
from prepare import remote, SSH
folder=Path('C:/pim_gemv/reports/neighborhood-speedup-20261111/cache-recovery-r1');folder.mkdir(exist_ok=False)
artifacts=folder/'artifacts';artifacts.mkdir(exist_ok=True)
plan=remote(r'''
import hashlib,json,os,pathlib,shutil,subprocess,tarfile,time
root=pathlib.Path('/home/xfy/projects/pim-gemv-gem5-g1/upstream/gem5-fed0e07e930fecf1e73dce94dd44e69a5bf70c46/build/PIM_MICRO').resolve()
dest=pathlib.Path('/dev/shm/pim-neighborhood-cache-20261111-r1');dest.mkdir(exist_ok=False)
assert int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024>34*1024**3
active=[]
for p in pathlib.Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  if (p/'comm').read_text().strip() in ('gem5.opt','cc1plus','collect2','ld','scons'):active.append(p.name)
 except OSError:pass
assert not active,active
paths=sorted((p for p in root.rglob('*.o') if p.is_file() and not p.is_symlink() and p.stat().st_nlink==1),key=lambda p:p.stat().st_size,reverse=True)
selected=[];total=0
for p in paths:
 stat=p.stat();assert p.resolve().is_relative_to(root)
 with p.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
 selected.append(dict(path=p.relative_to(root).as_posix(),bytes=stat.st_size,mtime_ns=stat.st_mtime_ns,sha256=digest));total+=stat.st_size
 if total>=1024*1024**2:break
assert 1024*1024**2<=total<1040*1024**2
archive=dest/'objects.tar.gz'
with tarfile.open(archive,'w:gz',compresslevel=1) as tar:
 for row in selected:tar.add(root/row['path'],arcname=row['path'],recursive=False)
with archive.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
result=dict(root=str(root),ram_directory=str(dest),archive=str(archive),archive_bytes=archive.stat().st_size,archive_sha256=digest,files=selected,total_bytes=total,disk_free_before=shutil.disk_usage(root).free)
(dest/'manifest.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
''',timeout=100)
(folder/'cache-offload-plan.json').write_text(json.dumps(plan,indent=2)+'\n')
archive=artifacts/'build-objects.tar.gz'
with archive.open('xb') as out:
 r=subprocess.run(SSH+['cat',plan['archive']],stdout=out,stderr=subprocess.PIPE,timeout=150,creationflags=0x08000000)
assert r.returncode==0,r.stderr.decode(errors='replace')[-1000:]
with archive.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==plan['archive_sha256']
assert archive.stat().st_size==plan['archive_bytes']
expected={row['path']:row for row in plan['files']}
with tarfile.open(archive,'r:gz') as tar:
 members=tar.getmembers();assert len(members)==len(expected)
 for member in members:
  assert member.isfile() and member.name in expected
  row=expected[member.name];assert member.size==row['bytes']
  f=tar.extractfile(member);assert hashlib.file_digest(f,'sha256').hexdigest()==row['sha256']
print(json.dumps(dict(phase='local_archive_verified',files=len(expected),bytes=plan['total_bytes'],compressed=plan['archive_bytes'])),flush=True)
receipt=remote('expected='+repr(plan)+'\n'+r'''
import hashlib,json,os,pathlib,shutil,time
root=pathlib.Path(expected['root']).resolve();dest=pathlib.Path(expected['ram_directory']).resolve();moved=[]
assert root.name=='PIM_MICRO' and str(root).startswith('/home/xfy/projects/pim-gemv-gem5-g1/upstream/')
assert dest.parent==pathlib.Path('/dev/shm') and dest.name=='pim-neighborhood-cache-20261111-r1'
for row in expected['files']:
 source=root/row['path'];target=dest/'objects'/row['path']
 assert source.resolve().is_relative_to(root) and not source.is_symlink() and source.suffix=='.o'
 stat=source.stat();assert (stat.st_size,stat.st_mtime_ns)==(row['bytes'],row['mtime_ns'])
 with source.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==row['sha256']
 target.parent.mkdir(parents=True,exist_ok=True);assert not target.exists()
 shutil.copy2(source,target)
 with target.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==row['sha256']
 source.unlink();source.symlink_to(target);assert source.is_file() and source.stat().st_size==row['bytes'];moved.append(row['path'])
out=dict(time=time.time(),moved_files=len(moved),moved_bytes=expected['total_bytes'],disk_free_after=shutil.disk_usage(root).free,mem_available=int(pathlib.Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])*1024,archive_sha256=expected['archive_sha256'],restore_before_build_after_reboot=True)
assert min(out['disk_free_after'],out['mem_available'])>=32*1024**3
(dest/'offload-complete.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out))
''',timeout=100)
(folder/'cache-offload-complete.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt,indent=2))
