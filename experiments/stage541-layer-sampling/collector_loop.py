"""Local evidence/archive helper; it never launches or restarts simulations."""
import json
import time
from pathlib import Path
from collect_once import main,REPORT

if __name__=='__main__':
    started=time.monotonic();last=None
    while time.monotonic()-started<73*3600:
        try:
            x=main()
            event=dict(time=x['time'],status=x['state']['status'],current=x['state']['current'],
                       formal=x['formal_validated'],validated=x['locally_validated'])
            key=(event['status'],event['current'],event['validated'])
            if key!=last:print(json.dumps(event),flush=True);last=key
            if x['completed'] or x['state']['status']=='failed':break
            if not x['controller_identity_matches']:
                raise RuntimeError('controller identity missing/changed; no restart authorized by collector')
        except BaseException as exc:
            event=dict(time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),error=repr(exc),simulations_restarted=False)
            with (REPORT/'collector-errors.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(event)+'\n')
            print(json.dumps(event),flush=True)
        time.sleep(60)
