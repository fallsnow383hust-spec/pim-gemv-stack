"""Remote bounded FIFO -> framed gzip transport. No trace disk files."""
import hashlib
import json
import os
from pathlib import Path
import queue
import resource
import struct
import sys
import threading
import zlib
from gate_probe import proc

FRAME=struct.Struct('!BII32s')


def main():
    root=Path(sys.argv[1]).resolve();names=sys.argv[2:]
    if root.parent.name in ('qwen32b-rss-20261103-v1','qwen32b-timing-input-v1','qwen32b-timing-input-v2','qwen32b-timing-input-v3'):
        assert root.parent==Path(__file__).resolve().parent and root.name=='qwen32b-first-v1' and names==['selected']
    else:
        assert root.parent.name=='qwen32b-capture-20261102-v1'
    assert 1<=len(names)<=2 and all(n in ('selected','full') for n in names)
    resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3));resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.sched_setaffinity(0,{2})
    identity=proc(os.getpid());identity['affinity']=sorted(os.sched_getaffinity(0))
    identity_path=root/'bridge-identity.json';temporary=root/'bridge-identity.json.tmp'
    temporary.write_text(json.dumps(identity,indent=2)+'\n');temporary.replace(identity_path)
    stream_to(root,names,sys.stdout.buffer)


def stream_to(root,names,output,*,handshake_context=None):
    """The same frame stream, optionally hosted by the controller itself."""
    q=queue.Queue(maxsize=128) # each item <=128 KiB: <=16 MiB queue
    results={};errors=[]
    def reader(sid,name):
        try:
            plain=hashlib.sha256();compressed=hashlib.sha256();raw_bytes=0;gzip_bytes=0;seq=0
            zipper=zlib.compressobj(1,zlib.DEFLATED,31)
            with (root/(name+'.fifo')).open('rb',buffering=0) as f:
                while b:=f.read(64*1024):
                    plain.update(b);raw_bytes+=len(b);out=zipper.compress(b)
                    if out:
                        assert len(out)<=128*1024
                        compressed.update(out);gzip_bytes+=len(out);q.put((sid,seq,out));seq+=1
            out=zipper.flush();assert len(out)<=128*1024
            if out:compressed.update(out);gzip_bytes+=len(out);q.put((sid,seq,out));seq+=1
            results[name]=dict(frames=seq,plain_bytes=raw_bytes,plain_sha256=plain.hexdigest(),gzip_bytes=gzip_bytes,gzip_sha256=compressed.hexdigest())
        except BaseException as e:errors.append(dict(stream=name,error=repr(e)))
        finally:q.put((sid,-1,b''))
    for sid,name in enumerate(names):threading.Thread(target=reader,args=(sid,name),daemon=True).start()
    def emit(sid,seq,data):
        output.write(FRAME.pack(sid,seq,len(data),hashlib.sha256(data).digest()))
        output.write(data);output.flush()
    handshake=dict(protocol='qwen32b-gzip-frames-v1',streams=names,queue_max_bytes=16*1024*1024)
    if handshake_context:handshake.update(handshake_context)
    emit(254,0,json.dumps(handshake).encode())
    ended=0
    while ended<len(names):
        sid,seq,data=q.get()
        if seq==-1:ended+=1;continue
        emit(sid,seq,data)
    emit(255,0,json.dumps(dict(status='failed' if errors else 'complete',streams=results,errors=errors)).encode())
    if errors:raise SystemExit(2)
    return results


if __name__=='__main__':main()
