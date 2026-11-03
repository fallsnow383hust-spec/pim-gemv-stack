"""Collect the requested complete layer first. Subsequent units use the same frozen pairs."""
import argparse
import base64
import hashlib
import io
import shutil
import subprocess
import tarfile
from datetime import datetime,timezone

from evidence import HERE,HIST,REPORT,GEOMETRIES,archived_baseline,audit_case,manifest,read
from launch import SSH,save


def main(scope):
    m,files=manifest()
    for key,p in {'parallel_worker.py':HERE/'parallel_worker.py','PARALLEL.md':REPORT/'PARALLEL.md'}.items():
        files[key]=p
        m['files'][key]=hashlib.sha256(p.read_bytes()).hexdigest()
    order = ['qwen7b-layer-005'] if scope=='layer5' else [u for u in m['order'] if not u.endswith('layer-005')]
    m['order']=order
    if scope=='rest':
        assert read(REPORT/'raw/layer5-v3/status.json')['phase']=='complete'
    raw=REPORT/'raw'/(scope+'-v3')
    raw.mkdir(exist_ok=False)
    plan=raw/'manifest.json'
    save(plan,m)
    for unit in order:
        baseline=archived_baseline(m,unit)
        if unit=='qwen7b-layer-005':
            prior=REPORT.parent/'qwen-layer5-prefetch/raw/runs/q7_full-4-off/receipt.json'
            assert baseline['measurement_sha256']==read(prior)['measurement_sha256']
        save(raw/('base-'+unit+'-4-off.json'),baseline)
    bundle=io.BytesIO()
    with tarfile.open(fileobj=bundle,mode='w:gz') as tar:
        for name,path in {**files,'manifest.json':plan}.items():
            tar.add(path,arcname=name,recursive=False)
    data=bundle.getvalue()
    root='/dev/shm/pim-llm-parallel-'+scope+'-20261103-v3'
    cmd=f'set -eu; umask 077; mkdir {root}; cd {root}; head -c {len(data)} | tar xzf -; exec python3 -Bu {root}/parallel_worker.py'
    status=dict(phase='launch',started=datetime.now(timezone.utc).isoformat(),accepted=0)
    mark=raw/'status.json'
    save(mark,status)
    with (raw/'live.log').open('xb') as log, subprocess.Popen([*SSH,cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log) as proc:
        import json
        def receive(kind):
            line=proc.stdout.readline()
            if not line:
                raise RuntimeError(f'SSH ended before {kind}; see live.log')
            msg=json.loads(line)
            assert msg['kind']==kind
            return msg
        try:
            proc.stdin.write(data)
            proc.stdin.flush()
            for unit in order:
                msg=receive('input')
                assert msg['unit']==unit
                if msg['upload']:
                    with (HIST/'traces'/m['cases'][unit]['file']).open('rb') as stream:
                        shutil.copyfileobj(stream,proc.stdin,2**20)
                    proc.stdin.flush()
                status.update(phase='replay',unit=unit)
                save(mark,status)
                base=read(raw/f'base-{unit}-4-off.json')['counts']
                tags=[k for k in GEOMETRIES if k!='base']
                for i,tag in enumerate(tags):
                    if i%2==0:
                        pair=receive('pair')
                        assert pair['unit']==unit and pair['tags']==tags[i:i+2]
                        save(raw/(unit+'-'+tag+'-pair.json'),pair)
                    msg=receive('case')
                    assert (msg['unit'],msg['tag'],msg['lane'])==(unit,tag,i%2)
                    blob=base64.b64decode(msg['blob'],validate=True)
                    ident=f'{tag}-{unit}-4-off'
                    with (raw/(ident+'.tar.gz')).open('xb') as out:
                        out.write(blob)
                    row=audit_case(blob,m,unit,tag)
                    assert row['peak_service_memory']<=5*2**30
                    for key in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
                        assert row['counts'][key]==base[key]
                    save(raw/(ident+'.json'),row)
                    status.update(accepted=status['accepted']+1,last=ident)
                    save(mark,status)
                    proc.stdin.write((tag+'\n').encode())
                    proc.stdin.flush()
            receive('done')
            proc.stdin.close()
            assert proc.wait(timeout=60)==0 and status['accepted']==len(order)*6
            status.update(phase='complete',ended=datetime.now(timezone.utc).isoformat())
            save(mark,status)
        except BaseException as exc:
            status.update(phase='interrupted',error=repr(exc))
            save(mark,status)
            proc.stdin.close()
            raise


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('scope',choices=['layer5','rest'])
    main(parser.parse_args().scope)
