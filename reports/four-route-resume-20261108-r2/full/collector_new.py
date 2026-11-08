"""Reuse the frozen independent full-model validator only for new results."""
import json
from pathlib import Path
import sys
import time
import traceback
ROOT=Path(__file__).resolve().parent
# The frozen validator lives with the packaged runtime, not beside this client.
sys.path.insert(0,str(ROOT/'bundle'))
import client
client.REPO=Path('C:/pim_gemv');client.REPORT=ROOT
client.ROOT='/dev/shm/pim-full-resume-20261108-r2';client.UNIT='pim-full-resume-20261108-r2'

def query():
    code="""import pathlib,json,time,subprocess
r=pathlib.Path('/dev/shm/pim-full-resume-20261108-r2')
p=r/'collector-alive.json';q=p.with_suffix('.writing');q.write_text(json.dumps({'time':time.time()}));q.replace(p)
out={n:json.loads((r/n).read_text()) if (r/n).exists() else None for n in ['activation-window.json','failure.json','complete.json','manifest.json']}
u=subprocess.check_output(['systemctl','--user','show','pim-full-resume-20261108-r2.service','-p','ActiveState','-p','MainPID'],text=True)
out['unit']=dict(s.split('=',1) for s in u.splitlines());print(json.dumps(out))
"""
    import shlex
    return json.loads(client.remote('python3 -B -c '+shlex.quote(code),capture_output=True,timeout=45).stdout)

def main():
    (ROOT/'accepted').mkdir(exist_ok=False)
    until=time.time()+3600;failures=0
    while time.time()<until:
        s=query()
        if s['activation-window.json']:break
        time.sleep(10)
    else:raise TimeoutError('full-model service not activated within one hour')
    plan=s['manifest.json'];client.save(ROOT/'manifest.json',plan)
    while time.time()<plan['deadline_utc']+300:
        try:
            s=query();names=client.collect(plan);failures=0
            if (s['failure.json'] or s['complete.json']) and s['unit']['MainPID']=='0':
                client.finish(plan,names,0 if s['complete.json'] else 1)
                return
        except Exception:
            failures+=1;client.save(ROOT/'collection-error.json',dict(time=time.time(),attempt=failures,error=traceback.format_exc()))
            if failures>=6:raise
        time.sleep(20)
    raise TimeoutError('collector deadline')

if __name__=='__main__':
    try:main()
    except BaseException:
        client.save(ROOT/'collector-failure.json',dict(time=time.time(),error=traceback.format_exc()));raise
