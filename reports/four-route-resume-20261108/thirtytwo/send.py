"""Frozen normalization, acknowledged bounded wire frames, sequential acceptance."""
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
import traceback
import zlib
from common import *
from transport import Sender
from send_base import candidates, check_parts
from stream_native import Normalizer, make_header
from receive_stream import ChunkReader
from collect import collect

ROOT = Path(__file__).resolve().parent


def send(settings, job, deadline):
    name = job['name']; d = ROOT/'sender'/name
    d.mkdir(parents=True)
    check_parts(settings)
    start = time.monotonic()
    normal, h, z = Normalizer(settings['remap']), hashlib.sha256(), zlib.compressobj(1)
    counts = dict(warm_cpu=0,warm_pim=0,measured_cpu=0,measured_pim=0,lookahead=0)
    plain = wire = emitted = 0
    token = (ROOT/'replay-session.key').read_bytes().hex()
    result = dict(status='failed',job=name,started_utc=time.time())
    with (d/'ssh.stderr.log').open('xb') as log:
        link = Sender(SSH+['-W',f'127.0.0.1:{PORT}','pim-server'],dict(job=name,token=token),log,
                      min(deadline,time.time()+CASE_SECONDS),HIDDEN)
        try:
            def frame(data):
                nonlocal wire
                for offset in range(0,len(data),65536):
                    part=data[offset:offset+65536]
                    link.send(b'D'+part); wire+=len(part)
            def emit(data):
                nonlocal plain
                h.update(data); plain+=len(data)
                frame(z.compress(data))
            baseline=read(ROOT/'baseline-index.json')[job['baseline']]
            emit((json.dumps(make_header(settings,baseline['job']),separators=(',',':'))+'\n').encode())
            emit((json.dumps(settings['vm_map'],separators=(',',':'))+'\n').encode())
            warm,end=job['warmup_begin'],job['end'];pending=bytearray()
            paths=[Path(p['path']) for p in settings['local_parts']]
            with gzip.GzipFile(fileobj=io.BufferedReader(ChunkReader(paths),buffer_size=1<<20)) as f:
                for seq,raw in candidates(f,warm,end):
                    assert seq==warm+emitted
                    pending.extend(normal.line(raw,seq,warm));emitted+=1
                    if seq==end:counts['lookahead']+=1
                    else:counts[('warm_' if seq<job['begin'] else 'measured_')+('pim' if b'"event":"PIM_OP"' in raw else 'cpu')]+=1
                    if len(pending)>=1<<20:emit(bytes(pending));pending.clear()
                    if emitted%100000==0:
                        assert time.time()<link.deadline
                        save(ROOT/'progress.json',dict(job=name,emitted=emitted,expected=end-warm+int(end<settings['plan']['source_total']),
                                                      seconds=time.monotonic()-start,plain_bytes=plain,wire_bytes=wire,at=time.time()))
            if pending:emit(bytes(pending))
            frame(z.flush())
            assert emitted==end-warm+int(end<settings['plan']['source_total'])
            assert counts['measured_pim']==job['expected_pim']
            assert counts['measured_cpu']+counts['measured_pim']==end-job['begin']
            trailer=dict(normalized_plain_sha256=h.hexdigest(),plain_bytes=plain,emitted=emitted,
                         counts=counts,sender_seconds=time.monotonic()-start)
            if job['case']!='baseline':assert h.hexdigest()==baseline['normalized_plain_sha256'], 'normalized input differs from accepted baseline'
            link.send(b'E'+json.dumps(trailer,separators=(',',':')).encode())
            link.close()
            # A final ACK loss is not success. The independently fetched producer
            # receipt must exactly match our complete input hash and counts.
            until=min(deadline,time.time()+300)
            while True:
                r=remote("import json;from pathlib import Path;p=Path(%r);root=Path(%r);print(json.dumps({'result':json.loads((p/'result.json').read_text()) if (p/'result.json').exists() else None,'ready':(p/'ready-to-collect.json').exists(),'failure':(root/'failure.json').exists()}))"%(SERVER+'/runs/'+name,SERVER))
                if r['result']:
                    assert r['result']['status']=='validated' and r['result']['simulator_returncode']==0,r
                    if r['ready']:break
                assert not r['failure'] and time.time()<until,'producer/result unavailable after transfer'
                time.sleep(5)
            check_parts(settings)
            result.update(status='validated',transport=trailer,server=r['result'],verification_ssh_returncode=0)
            save(d/'sender-result.json',dict(result,reconnects=link.reconnects,ssh_exits=link.exits,seconds=time.monotonic()-start))
            return collect(ROOT,settings,job,trailer,deadline)
        except BaseException:
            result['error']=traceback.format_exc()
            raise
        finally:
            link.close()
            result.update(seconds=time.monotonic()-start,reconnects=link.reconnects,ssh_exits=link.exits,ended_utc=time.time())
            save(d/'sender-result.json',result)


def main():
    pin();verify_manifest(ROOT)
    with (ROOT/'sender.once').open('x') as f:f.write(str(time.time()))
    window=read(ROOT/'activation-window.json');deadline=window['deadline_utc']
    settings=read(ROOT/'settings.json');done=[]
    for job in read(ROOT/'jobs.json'):
        assert time.time()<deadline
        while True:
            status=remote("import pathlib,json;r=pathlib.Path(%r);p=r/'pre-case.json';print(json.dumps({'pre':json.loads(p.read_text()) if p.exists() else None,'failed':(r/'failure.json').exists()}))"%SERVER)
            assert not status['failed'] and time.time()<deadline
            if status['pre'] and status['pre']['job']==job['name']:break
            time.sleep(10)
        case_deadline=min(deadline,window['baseline_deadline_utc']) if job['case']=='baseline' else deadline
        a=send(settings,job,case_deadline);done.append(a)
        save(ROOT/'CHECKPOINT.json',dict(status='running' if len(done)<46 else 'complete',accepted=len(done),planned=46,
                                       accepted_jobs=[r['job'] for r in done],last=a,updated_at=time.time()))
    save(ROOT/'sender-complete.json',dict(status='complete',accepted=len(done),at=time.time()))


if __name__=='__main__':
    try:main()
    except BaseException:
        failure=dict(at=time.time(),error=traceback.format_exc())
        save(ROOT/'sender-failure.json',failure)
        try:
            window=read(ROOT/'activation-window.json')
            receipt=remote("import json;from pathlib import Path;p=Path(%r);w=json.loads((p/'activation-window.json').read_text());assert w['invocation']==%r;f=p/'abort-request.json';value=%r;f.write_text(json.dumps(value));print(json.dumps({'stored':True,'invocation':w['invocation']}))"%(SERVER,window['invocation'],failure),timeout=25)
            save(ROOT/'failure-close-request.json',receipt)
        except BaseException as exc:
            save(ROOT/'failure-close-request.json',dict(stored=False,error=repr(exc),server_fallback='same-case transport timeout / ten-minute idle deadline / batch hard deadline'))
        raise
