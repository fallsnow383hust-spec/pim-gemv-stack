"""Send only the newly converted GGUF to the protected receiver; bounded memory."""
import hashlib
import json
import struct
import subprocess
import sys
import time
import threading
from functools import partial
from local_common import ROOT,REPORT,guard as preparation_guard,save,single_cpu
from validate_gguf import PayloadAudit
sys.path.insert(0,str(ROOT/'experiments/stage541-layer-sampling'))
import remote_access


BASE='/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1'


def recovery_state():
    code="import sys,json;sys.path.insert(0,"+repr(BASE)+");from model_resume1 import live_state;print(json.dumps(live_state()))"
    return remote_access.call(code)


def main(resume=False):
    import msvcrt
    lock=(REPORT/'model-upload.lock').open('a+b');lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    single_cpu()
    guard=preparation_guard
    if resume:
        policy=json.loads((REPORT/'resume1-windows-upload-authorization-20261103.json').read_text(encoding='utf8'))
        assert policy['user_reply']=='按 6.5/6 续传' and (policy['start_min_gib'],policy['start_samples'],policy['interval_seconds'],policy['runtime_min_gib'])==(6.5,3,10,6)
        baseline=json.loads((REPORT/'AUTHORIZATION.json').read_text(encoding='utf8'))
        assert policy['deadline_utc']==baseline['deadline_utc']
        guard=partial(preparation_guard,min_available_gib=policy['runtime_min_gib'])
    guard()
    conversion=json.loads((REPORT/'conversion-state.json').read_text());assert conversion['status']=='complete'
    model=REPORT/'inputs/Qwen2.5-32B-Instruct-bf16.gguf';assert model.stat().st_size==conversion['gguf_bytes']
    header=json.loads((REPORT/'gguf-independent-header.json').read_text())
    assert header['status']=='passed' and header['model_sha256']==conversion['gguf_sha256'] and header['model_bytes']==model.stat().st_size
    payload_audit=PayloadAudit(header['tensors'])
    label='resume1-' if resume else ''
    if resume:
        auth=json.loads((REPORT/'resume1-authorization.json').read_text(encoding='utf8'))
        assert auth['user_reply']=='同意续传' and auth['sha256']==header['model_sha256']
        checkpoint=json.loads((REPORT/'upload-interruption-20261102-1300.json').read_text())['observed']['receive']
        current=recovery_state()
        assert policy['model_sha256']==header['model_sha256'] and current['status']=='waiting_upload',current
        ready=json.loads((REPORT/'resume1-receiver-ready-20261103-0852.json').read_text(encoding='utf8'))['server']
        assert current['controller_ticks']==ready['actual']['start_ticks']
        remote=current
        assert checkpoint['bytes_received']<=remote['bytes_received'] and len(header['tensors'])==771
        admitted=[]
        for i in range(policy['start_samples']):
            if i:time.sleep(policy['interval_seconds'])
            admitted.append(preparation_guard(min_available_gib=policy['start_min_gib']))
        save('resume1-sender-admitted-'+str(time.time_ns())+'.json',dict(samples=admitted,policy=policy,receiver=remote))
    else:
        remote=remote_access.call("import json;from pathlib import Path;print((Path("+repr(BASE)+")/'model-receive-state.json').read_text())")
    assert remote['status']=='waiting_upload';offset=remote['bytes_received'];total=conversion['gguf_bytes']
    assert remote['total_bytes']==total and offset<total
    digest=hashlib.sha256()
    with model.open('rb') as source:
        remaining=offset
        while remaining:
            b=source.read(min(8*1024*1024,remaining));assert b;digest.update(b);payload_audit.feed(b);remaining-=len(b);guard()
        assert digest.hexdigest()==remote['prefix_sha256'],'receiver prefix differs from new converted model'
        if resume:
            save('resume1-local-prefix.json',dict(bytes=offset,sha256=digest.hexdigest(),tensor_payloads_verified=payload_audit.index,
                 at=time.time(),status='local_prefix_verified',resource=guard()))
            guard()
            current=recovery_state()
            assert current['status']=='waiting_upload' and current['controller_ticks']==remote['controller_ticks'],current
            assert (current['bytes_received'],current['total_bytes'],current['prefix_sha256'])==(offset,total,digest.hexdigest())
            save('resume1-prefix-agreement.json',dict(bytes=offset,sha256=digest.hexdigest(),server=current,at=time.time()))
        bridge='fifo_upload_bridge_resume1.py' if resume else 'fifo_upload_bridge.py'
        argv=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server','python3 -B '+BASE+'/'+bridge]
        started=time.time();state=dict(status='uploading',started=started,offset=offset,total=total,command=argv)
        with (REPORT/(label+'model-upload-ssh.stdout.log')).open('ab') as out,(REPORT/(label+'model-upload-ssh.stderr.log')).open('ab') as err:
            p=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=out,stderr=err);state['ssh_pid']=p.pid;save(label+'model-upload-state.json',state)
            done=threading.Event()
            def watchdog():
                while not done.wait(2):
                    try:guard()
                    except BaseException as e:
                        save(label+'model-upload-guard-failure.json',dict(error=repr(e),at=time.time()))
                        p.terminate();return
            threading.Thread(target=watchdog,daemon=True).start()
            try:
                p.stdin.write(struct.pack('!QQ',offset,total));last=0
                while offset<total:
                    b=source.read(min(8*1024*1024,total-offset));assert b;payload_audit.feed(b);p.stdin.write(b);digest.update(b);offset+=len(b)
                    if time.time()-last>=5:state.update(offset=offset,resource=guard(),updated=time.time());save(label+'model-upload-state.json',state);last=time.time()
                p.stdin.close();assert p.wait(timeout=60)==0
                assert digest.hexdigest()==conversion['gguf_sha256'],'new local model changed after conversion'
                payload_audit.finish()
                state.update(status='sent_pending_receiver_verification',offset=offset,sha256=digest.hexdigest(),tensor_payloads_verified=payload_audit.index,ended=time.time());save(label+'model-upload-state.json',state)
            except BaseException as e:
                state.update(status='interrupted',offset=offset,error=repr(e),ended=time.time());save(label+'model-upload-state.json',state)
                p.terminate()
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)
                raise
            finally:done.set()


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--resume1'])
    if sys.argv[1:]:
        try:main(True)
        except BaseException as e:
            save('resume1-uploader-failure-'+str(time.time_ns())+'.json',dict(error=repr(e),at=time.time()));raise
    else:main()
