"""Reattach only the archive reader after its JSON-key comparison bug.

Never builds, uploads inputs, starts a simulator/service, or reruns a case.
"""
import subprocess
import time
import traceback
from client import ROOT,UNIT,REPORT,SSH,read,save,remote,collect

def main():
    plan=read(REPORT/'manifest.json')
    hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 43200 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        assert hold.stdout.readline().strip()==b'READY'
        remote(f'test -f {ROOT}/manifest.json && test -f {ROOT}/gate-passed.json',timeout=30)
        import json
        assert json.loads(remote(f'cat {ROOT}/build.json',capture_output=True,timeout=30).stdout)==read(REPORT/'build.json')
        deadline=time.monotonic()+12*3600
        while True:
            try:names=collect(plan)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:
                print('Collection read retry',repr(exc),flush=True);time.sleep(15);continue
            if 'complete.json' in names:break
            if 'failure.json' in names or 'guard-failure.json' in names:
                raise RuntimeError('remote failure preserved; collection cannot rerun experiment')
            if time.monotonic()>deadline:raise TimeoutError('collection deadline')
            time.sleep(15)
        with (REPORT/'raw/resources.jsonl').open('wb') as out:remote(f'cat {ROOT}/resources.jsonl',stdout=out,timeout=30)
        assert len(list((REPORT/'accepted').glob('*.json')))==8
        save(REPORT/'COMPLETE.json',dict(accepted=8,utc=time.time(),remote_complete=read(REPORT/'raw/complete.json'),collection_recovered=True))
        # Preserve a final task-owned inventory before the last SSH session can
        # end. Historical experiments and other users are not scanned.
        script="import pathlib,json; r=pathlib.Path('%s'); print(json.dumps([str(p.relative_to(r)) for p in r.rglob('*') if p.is_file()]))"%ROOT
        import shlex,json
        save(REPORT/'remote-files.json',json.loads(remote('python3 -B -c '+shlex.quote(script),capture_output=True,timeout=30).stdout))
    except Exception:
        save(REPORT/f'collection-failure-{int(time.time())}.json',dict(error=traceback.format_exc()));raise
    finally:hold.stdin.close();hold.wait(timeout=30)
if __name__=='__main__':main()
