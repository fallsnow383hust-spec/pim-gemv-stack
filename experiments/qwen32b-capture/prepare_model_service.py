"""Deploy new receipt/loading tools and launch the approved service exactly once."""
import base64
import hashlib
import json
import sys
import time
from local_common import ROOT,REPORT,guard,save
sys.path.insert(0,str(ROOT/'experiments/stage541-layer-sampling'))
import remote_access


LAUNCH=r'''
import base64,hashlib,json,os,resource,subprocess,sys,time
from datetime import datetime
from pathlib import Path
r=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1')
x=json.load(sys.stdin);assert r.is_dir() and not r.is_symlink()
assert not (r/'model-controller.once').exists(),'model service already attempted'
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:cmd=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
 except (FileNotFoundError,ProcessLookupError):continue
 assert str(r) not in cmd,('existing task process',p.name,cmd)
unit='pim-qwen32b-first-20261102.service'
check=subprocess.run(['systemctl','--user','show',unit,'--property=LoadState','--value'],text=True,capture_output=True,timeout=10)
assert check.stdout.strip()=='not-found',('unit exists',check.stdout,check.stderr)
auth=json.loads((r/'AUTHORIZATION.json').read_text());assert auth==x['authorization']
remaining=int(datetime.fromisoformat(auth['deadline_utc']).timestamp()-time.time());assert remaining>0
gib=2**30;stat=os.statvfs(r);free=stat.f_bavail*stat.f_frsize
mem={a.split(':')[0]:int(a.split()[1])*1024 for a in Path('/proc/meminfo').read_text().splitlines() if a.startswith('MemAvailable:')}
assert free>=96*gib and mem['MemAvailable']>=32*gib
before=sum(p.stat().st_size for p in r.rglob('*') if p.is_file())
assert before+x['transfer']['bytes']+64*1024**2<64*gib,'new server persistent budget'
assert not list(r.glob('Qwen2.5-32B-Instruct-bf16.gguf*'))
manifest={}
for name,encoded in x['files'].items():
 assert '/' not in name and '\\' not in name
 data=base64.b64decode(encoded);assert len(data)<128*1024
 p=r/name
 if p.exists():
  old=p.read_bytes()
  if old!=data:
   assert name=='stream_bridge.py'
   backup=r/'stream_bridge.small-gate.py';assert not backup.exists();backup.write_bytes(old)
 else:old=None
 if old!=data:p.write_bytes(data)
 assert p.read_bytes()==data
 if name.endswith('.py'):compile(data,str(p),'exec')
 manifest[name]={'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
(r/'model-transfer-plan.json').write_text(json.dumps(x['transfer'],indent=2)+'\n')
(r/'qwen32b-input-contract.json').write_text(json.dumps(x['contract'],indent=2)+'\n')
launch={'remaining_seconds':remaining,'preflight':{'free_bytes':free,'new_persistent_bytes':before,'mem':mem},'files':manifest}
(r/'model-service-deployment.json').write_text(json.dumps(launch,indent=2)+'\n')
argv=['systemd-run','--user','--unit='+unit,'--collect',
 '-p','MemoryAccounting=yes','-p','MemoryHigh=6G','-p','MemoryMax=7G','-p','MemorySwapMax=0',
 '-p','LimitAS=137438953472','-p','LimitCORE=0','-p','CPUAffinity=2','-p','TasksMax=64',
 '-p','KillMode=control-group','-p','TimeoutStopSec=10','-p','OOMPolicy=kill',
 '-p','RuntimeMaxSec='+str(remaining),'-p','WorkingDirectory='+str(r),
 '-p','StandardOutput=append:'+str(r/'model-service.log'),'-p','StandardError=append:'+str(r/'model-service.log'),
 '/usr/bin/python3','-B',str(r/'model_controller.py')]
p=subprocess.run(argv,text=True,capture_output=True,timeout=20)
launch.update(command=argv,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr,at=time.time())
(r/'model-service-launch.json').write_text(json.dumps(launch,indent=2)+'\n')
print(json.dumps(launch))
'''


def main():
    guard()
    assert not (REPORT/'model-service-launch.json').exists(),'inspect prior launch; never repeat blindly'
    header=json.loads((REPORT/'gguf-independent-header.json').read_text());assert header['status']=='passed'
    assert json.loads((REPORT/'small-compatibility-preservation.json').read_text())['status']=='passed'
    assert json.loads((REPORT/'small-stream-audit.json').read_text())['status']=='passed'
    assert json.loads((REPORT/'small-independent-numeric.json').read_text())['passed'] is False
    files={}
    for name in ['model_controller.py','model_transfer_protocol.py','fifo_upload_bridge.py','stream_bridge.py']:
        p=ROOT/'experiments/qwen32b-capture'/name;files[name]=base64.b64encode(p.read_bytes()).decode()
    transfer=dict(bytes=header['model_bytes'],sha256=header['model_sha256'],revision='5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd')
    payload=dict(files=files,authorization=json.loads((REPORT/'AUTHORIZATION.json').read_text()),transfer=transfer,
                 contract=json.loads((REPORT/'input-contract.json').read_text()))
    result=remote_access.call(LAUNCH,payload);save('model-service-launch.json',result)
    assert result['returncode']==0,result
    for name,value in result['files'].items():assert hashlib.sha256(base64.b64decode(files[name])).hexdigest()==value['sha256']
    return result


if __name__=='__main__':main()
