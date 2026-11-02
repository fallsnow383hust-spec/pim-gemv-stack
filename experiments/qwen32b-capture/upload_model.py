"""Send only the newly converted GGUF to the protected receiver; bounded memory."""
import hashlib
import json
import struct
import subprocess
import sys
import time
import threading
from local_common import ROOT,REPORT,guard,save,single_cpu
from validate_gguf import PayloadAudit
sys.path.insert(0,str(ROOT/'experiments/stage541-layer-sampling'))
import remote_access


def main():
    import msvcrt
    lock=(REPORT/'model-upload.lock').open('a+b');lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    single_cpu();guard()
    conversion=json.loads((REPORT/'conversion-state.json').read_text());assert conversion['status']=='complete'
    model=REPORT/'inputs/Qwen2.5-32B-Instruct-bf16.gguf';assert model.stat().st_size==conversion['gguf_bytes']
    header=json.loads((REPORT/'gguf-independent-header.json').read_text())
    assert header['status']=='passed' and header['model_sha256']==conversion['gguf_sha256'] and header['model_bytes']==model.stat().st_size
    payload_audit=PayloadAudit(header['tensors'])
    remote=remote_access.call("import json;from pathlib import Path;print((Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1')/'model-receive-state.json').read_text())")
    assert remote['status']=='waiting_upload';offset=remote['bytes_received'];total=conversion['gguf_bytes']
    assert remote['total_bytes']==total and offset<total
    digest=hashlib.sha256()
    with model.open('rb') as source:
        remaining=offset
        while remaining:
            b=source.read(min(8*1024*1024,remaining));assert b;digest.update(b);payload_audit.feed(b);remaining-=len(b);guard()
        assert digest.hexdigest()==remote['prefix_sha256'],'receiver prefix differs from new converted model'
        base='/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1'
        argv=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server','python3 -B '+base+'/fifo_upload_bridge.py']
        started=time.time();state=dict(status='uploading',started=started,offset=offset,total=total,command=argv)
        with (REPORT/'model-upload-ssh.stdout.log').open('ab') as out,(REPORT/'model-upload-ssh.stderr.log').open('ab') as err:
            p=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=out,stderr=err);state['ssh_pid']=p.pid;save('model-upload-state.json',state)
            done=threading.Event()
            def watchdog():
                while not done.wait(2):
                    try:guard()
                    except BaseException as e:
                        save('model-upload-guard-failure.json',dict(error=repr(e),at=time.time()))
                        p.terminate();return
            threading.Thread(target=watchdog,daemon=True).start()
            try:
                p.stdin.write(struct.pack('!QQ',offset,total));last=0
                while offset<total:
                    b=source.read(min(8*1024*1024,total-offset));assert b;payload_audit.feed(b);p.stdin.write(b);digest.update(b);offset+=len(b)
                    if time.time()-last>=5:state.update(offset=offset,resource=guard(),updated=time.time());save('model-upload-state.json',state);last=time.time()
                p.stdin.close();assert p.wait(timeout=60)==0
                assert digest.hexdigest()==conversion['gguf_sha256'],'new local model changed after conversion'
                payload_audit.finish()
                state.update(status='sent_pending_receiver_verification',offset=offset,sha256=digest.hexdigest(),tensor_payloads_verified=payload_audit.index,ended=time.time());save('model-upload-state.json',state)
            except BaseException as e:
                state.update(status='interrupted',offset=offset,error=repr(e),ended=time.time());save('model-upload-state.json',state)
                p.terminate()
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)
                raise
            finally:done.set()


if __name__=='__main__':main()
