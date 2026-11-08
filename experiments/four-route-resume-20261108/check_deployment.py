"""Read-only runtime checks and atomic preparation-only launcher deployment."""
import base64
import json
import time
from prepare import OUT,SOURCE,REMOTE,remote,sha,read,write

def main():
    data=(SOURCE/'server_start.py').read_bytes();write(OUT/'server_start.py',data.decode())
    result=remote('''import pathlib,json,hashlib,sys,os
root=pathlib.Path(%r)
r=root/'thirtytwo';sys.path.insert(0,str(r))
import common,controller
common.verify_manifest(r)
assert common.sha(r/'experiment')==common.BIN and common.sha(r/'stock')==common.STOCK
budget=controller.trace_bytes()+768*1024**2
assert budget<8*1024**3,budget
assert not any((r/n).exists() for n in ['controller.once','sender.once','runs','activation-window.json'])
p=pathlib.Path('/dev/shm/pim-pt5-resume-20261108-v1')
m=json.loads((p/'runtime-manifest.json').read_text())
assert all(hashlib.sha256((p/n).read_bytes()).hexdigest()==h for n,h in m['files'].items())
assert hashlib.sha256((p/'build-5-link-fix/pim_ooo').read_bytes()).hexdigest()==m['binary_sha256']
assert not any((p/n).exists() for n in ['controller.once','runs','activation-window.json'])
f=pathlib.Path('/dev/shm/pim-full-resume-20261108-v1');fm=json.loads((f/'manifest.json').read_text())
assert all(hashlib.sha256((f/n).read_bytes()).hexdigest()==h for n,h in fm['files'].items())
assert not any((f/n).exists() for n in ['attempt.once','cases','activation-window.json'])
print(json.dumps({'verified':True,'formal_started':0,'trace_budget_with_reserve':budget,'pt5_binary':m['binary_sha256'],'full_cases':len(fm['cases']),'full_retained':len(fm['carried_cases'])}))
'''%REMOTE)
    write(OUT/'deployment-check.json',dict(time=time.time(),**result))
    receipt=remote("import pathlib,base64,hashlib,json;p=pathlib.Path(%r)/'server_start.py';assert not p.exists();p.write_bytes(base64.b64decode(%r));print(json.dumps({'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))"%(REMOTE,base64.b64encode(data).decode()))
    assert receipt['sha256']==sha(OUT/'server_start.py')
    write(OUT/'launcher-deployment.json',dict(time=time.time(),**receipt))
    print(json.dumps(result))
if __name__=='__main__':main()
