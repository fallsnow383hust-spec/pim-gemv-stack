"""Hold a bounded SSH session while the host runs. Collect new evidence locally."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import tarfile
import time
import traceback

from remote_access import (HERE,MODELS,REPORT,ROOT,SSH,UNIT,build_only,inputs,read,
                           remote,save,send_sample,systemd)

def collect():
    query=(f"cd {ROOT} && find . -maxdepth 3 -type f \\( -name 'accepted.json' -o -name 'launch.json' "
           "-o -name 'failure.json' -o -name 'guard-failure.json' -o -name 'lane-failures.json' "
           "-o -name 'complete.json' -o -name 'gate-passed.json' \\) -printf '%P\\n'")
    entries=remote(query,capture_output=True,timeout=25).stdout.decode().splitlines()
    for name in sorted(entries):
        dst=REPORT/'raw'/name
        if dst.is_file() and not name.endswith('failures.json'):continue
        assert all(x not in ('','.','..') for x in name.split('/'))
        if name.endswith('/accepted.json'):
            tag,mode,_=name.split('/')
            names=['accepted.json','output.json','observer.json','walks.bin','launch.json','sim.log','input.log']
            if '-full-' in tag:names.append('producer.json')
            dst.parent.mkdir(parents=True,exist_ok=True)
            pack=dst.parent/'evidence.tgz'
            with pack.with_suffix('.part').open('wb') as out:
                remote(f'cd {ROOT}/{tag}/{mode} && tar -czf - '+' '.join(names),stdout=out,timeout=900)
            pack.with_suffix('.part').replace(pack)
            with tarfile.open(pack) as tar:
                assert sorted(tar.getnames())==sorted(names)
                # All names are whitelisted flat files, only the current case is written.
                for member in names:
                    assert tar.getmember(member).isfile()
                    dest=dst.parent/member
                    if member!='accepted.json':
                        with tar.extractfile(member) as src,dest.open('wb') as out:
                            import shutil
                            shutil.copyfileobj(src,out)
                receipt=json.load(tar.extractfile('accepted.json'))
            import hashlib
            for member,digest in receipt['evidence'].items():
                assert member in names
                with (dst.parent/member).open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==digest
            save(dst,receipt)
            if not tag.startswith('gate-'):save(REPORT/'results'/tag/(mode+'.json'),receipt)
            print('Collected',tag,mode,receipt['metrics']['cycles'],flush=True)
        else:
            row=json.loads(remote(f'cat {ROOT}/{name}',capture_output=True,timeout=25).stdout)
            save(dst,row)
            if name=='gate-passed.json':save(REPORT/name,row)
    return entries


def main():
    REPORT.mkdir(parents=True,exist_ok=True)
    # User-manager tmpfs is cleared at logout. One live noninteractive login spans
    # build, upload, simulation and archival. A 20h remote timeout bounds it.
    hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 73800 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        assert hold.stdout.readline().strip()==b'READY'
        prior=remote(f'if test -d {ROOT}; then echo exists; fi',capture_output=True).stdout.strip()
        if prior:
            # Only the scheduler preflight can be reattached here; never reuse a partial case.
            remote(f'test -f {ROOT}/inputs.json && test ! -e {ROOT}/gate-4k && test ! -e {ROOT}/gate-2m '
                   f'&& test ! -e {ROOT}/gate.jsonl && ! systemctl --user is-active --quiet {UNIT}.service')
            assert json.loads(remote(f'cat {ROOT}/build.json',capture_output=True).stdout)==read(REPORT/'build.json')
            assert json.loads(remote(f'cat {ROOT}/inputs.json',capture_output=True).stdout)==read(REPORT/'inputs.json')
        else:
            build_only()
            inputs()
            with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(send_sample,MODELS))
        p=subprocess.Popen(SSH+[systemd('run.py',UNIT,20*3600)],stdin=subprocess.DEVNULL)
        until=time.monotonic()+20*3600+60
        while p.poll() is None:
            if time.monotonic()>until:raise TimeoutError('controller wall budget')
            try:collect()
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as err:print('Collection retry',err,flush=True)
            time.sleep(20)
        names=collect()
        resources=REPORT/'raw/resources.jsonl'
        resources.parent.mkdir(parents=True,exist_ok=True)
        with resources.open('wb') as out:remote(f'test ! -e {ROOT}/resources.jsonl || cat {ROOT}/resources.jsonl',stdout=out)
        if p.returncode or 'complete.json' not in names:
            # Keep the failure log and small tails even once the remote login exits.
            diagnostic=remote(f"cd {ROOT} && find . -name sim.log -o -name input.log | sort | xargs -r -n 1 sh -c 'echo \"$0\"; tail -c 900 \"$0\"'",capture_output=True)
            (REPORT/'raw/diagnostic.log').write_bytes(diagnostic.stdout)
            raise RuntimeError('controller failed -- see collected diagnostic')
        assert len(list((REPORT/'results').glob('*/*.json')))==12
    except Exception:
        save(REPORT/f'campaign-failure-{int(time.time())}.json',dict(error=traceback.format_exc(),utc=time.time()))
        raise
    finally:
        hold.stdin.close();hold.wait(timeout=25)
