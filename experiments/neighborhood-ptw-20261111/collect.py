"""Collect bounded source/build/test evidence; preserve rejected attempts too."""
import argparse,json,subprocess
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--attempt',required=True);a=p.parse_args()
assert a.attempt.replace('-','').isalnum()
code='attempt='+repr(a.attempt)+'\n'+r'''
import hashlib,json,pathlib,subprocess,time
out=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')/attempt
d=dict(attempt=attempt,collected_at=time.time())
for name in ['result.json','source-manifest.json','variant/source-sha256.json']:
 p=out/name
 if p.exists():d[name]=json.loads(p.read_text())
d['logs']={}
for p in out.glob('*.log'):
 text=p.read_text(errors='replace')
 d['logs'][p.name]=text if len(text)<30000 else text[:9000]+'\n[compiler overload-candidate repetition elided]\n'+text[-12000:]
d['binaries']={}
for p in (out/'build').glob('*'):
 if p.is_file() and p.name in ['compat4','reference_compat4','neighborhood4','neighborhood5']:
  with p.open('rb') as f:d['binaries'][p.name]=dict(bytes=p.stat().st_size,sha256=hashlib.file_digest(f,'sha256').hexdigest())
d['service']=subprocess.run(['systemctl','--user','show','pim-'+attempt,'-p','ActiveState','-p','SubState','-p','MainPID'],capture_output=True,text=True).stdout
d['journal_tail']=subprocess.run(['journalctl','--user','-u','pim-'+attempt,'-n','8','--no-pager'],capture_output=True,text=True).stdout
print(json.dumps(d))
'''
cmd=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','pim-server','python3','-B','-']
r=subprocess.run(cmd,input=code.encode(),capture_output=True,timeout=40);assert r.returncode==0,r.stderr.decode(errors='replace');data=json.loads(r.stdout)
dest=Path(__file__).resolve().parent/'evidence'/(a.attempt+'-final.json');assert not dest.exists();dest.write_text(json.dumps(data,indent=2)+'\n')
summary=dict(attempt=a.attempt,accepted=data.get('result.json',{}).get('accepted'),error=data.get('result.json',{}).get('error'),service=data['service'])
summary['summaries']={name:[s for s in text.splitlines() if s.startswith(('SUMMARY','FAIL','METRIC'))] for name,text in data['logs'].items() if name not in ['prepare.log','configure.log','build.log']}
if not summary['accepted']:summary['build_tail']=data['logs'].get('build.log','')[-3500:]
print(json.dumps(summary,indent=2))
