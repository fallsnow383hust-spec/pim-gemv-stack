"""Local framed transport receiver; <=128 MiB chunks, aggregate new traces <8 GiB."""
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time
from local_common import ROOT,REPORT,GIB,guard,save,single_cpu

FRAME=struct.Struct('!BII32s');CHUNK=128*1024*1024


class ChunkReader(io.RawIOBase):
    def __init__(self,paths):self.paths=iter(paths);self.f=None
    def readable(self):return True
    def readinto(self,b):
        while True:
            if self.f is None:
                try:self.f=Path(next(self.paths)).open('rb')
                except StopIteration:return 0
            n=self.f.readinto(b)
            if n:return n
            self.f.close();self.f=None
    def close(self):
        if self.f:self.f.close()
        super().close()


class Sink:
    def __init__(self,root,name):
        self.root=root;self.name=name;self.parts=[];self.f=None;self.h=None;self.bytes=0;self.part_bytes=0;self.total=hashlib.sha256();self.next=0
    def write(self,data):
        self.total.update(data);self.bytes+=len(data)
        while data:
            if self.f is None:
                self.path=self.root/(self.name+f'-{len(self.parts):04d}.gzpart');self.f=self.path.open('xb');self.h=hashlib.sha256();self.part_bytes=0
            n=min(len(data),CHUNK-self.part_bytes);piece=data[:n];data=data[n:]
            self.f.write(piece);self.h.update(piece);self.part_bytes+=n
            if self.part_bytes==CHUNK:self.close_part()
    def close_part(self):
        if self.f:
            self.f.flush();os.fsync(self.f.fileno());self.f.close();self.f=None
            self.parts.append(dict(file=self.path.name,bytes=self.part_bytes,sha256=self.h.hexdigest()))
    def receipt(self):return dict(bytes=self.bytes,sha256=self.total.hexdigest(),parts=self.parts,frames=self.next)


def read_exact(f,n):
    out=bytearray()
    while len(out)<n:
        b=f.read(n-len(out))
        if not b:raise EOFError('transport closed before complete frame/footer')
        out.extend(b)
    return bytes(out)


def main(base='/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1', previous_trace_bytes=0, *,
         resource_guard=guard,ssh_argv=None,auth_bytes=None,expected_handshake=None):
    single_cpu();resource_guard()
    label=sys.argv[1];names=sys.argv[2:];assert label.replace('-','').isalnum() and names in [['selected'],['selected','full']]
    root=REPORT/'traces'/label;root.mkdir(parents=True,exist_ok=False)
    initial_bytes=previous_trace_bytes+sum(q.stat().st_size for q in (REPORT/'traces').rglob('*') if q.is_file())
    assert initial_bytes<8*GIB,'new local trace storage cap'
    command='python3 -B '+base+'/stream_bridge.py '+base+'/'+label+' '+' '.join(names)
    argv=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',command]
    if ssh_argv is not None:
        assert auth_bytes is not None and len(auth_bytes)==37 and expected_handshake
        argv=ssh_argv
    sinks={i:Sink(root,n) for i,n in enumerate(names)};started=time.time();last=0
    state=dict(status='starting',started=started,local_pid=os.getpid(),label=label,streams={})
    save(label+'-transport.json',state)
    with (REPORT/(label+'-ssh.stderr.log')).open('xb') as err:
        p=subprocess.Popen(argv,stdout=subprocess.PIPE,stdin=subprocess.PIPE if auth_bytes else subprocess.DEVNULL,stderr=err)
        state['ssh_pid']=p.pid;state['command']=argv;save(label+'-transport.json',state)
        watch_done=threading.Event()
        def watchdog():
            while not watch_done.wait(2):
                try:
                    resource_guard()
                    assert time.time()-started < (1800 if label.startswith('small') else 6*3600), 'transport deadline'
                    if label.startswith('small') and (REPORT/'small-gate-deadline.json').exists():
                        assert time.time()<json.loads((REPORT/'small-gate-deadline.json').read_text())['deadline_epoch'], 'original small gate deadline'
                except BaseException as e:
                    save(label+'-transport-guard.json',dict(error=repr(e),at=time.time(),resource=getattr(e,'snapshot',None)))
                    p.terminate();return
        threading.Thread(target=watchdog,daemon=True).start()
        try:
            if auth_bytes:
                p.stdin.write(auth_bytes);p.stdin.flush()
            while True:
                sid,seq,n,digest=FRAME.unpack(read_exact(p.stdout,FRAME.size));assert n<=128*1024
                data=read_exact(p.stdout,n);assert hashlib.sha256(data).digest()==digest,'frame SHA mismatch'
                if sid==254:
                    assert seq==0 and json.loads(data)['streams']==names
                    if expected_handshake:
                        assert state['status']=='starting' and all(json.loads(data).get(k)==v for k,v in expected_handshake.items()), 'service handshake identity'
                    state.update(status='receiving',handshake=json.loads(data));save(label+'-transport.json',state);continue
                if sid==255:
                    footer=json.loads(data);assert footer['status']=='complete'
                    for i,sink in sinks.items():
                        sink.close_part();expected=footer['streams'][names[i]]
                        assert sink.bytes==expected['gzip_bytes'] and sink.total.hexdigest()==expected['gzip_sha256'] and sink.next==expected['frames']
                    assert p.wait(timeout=30)==0
                    state.update(status='complete',ended=time.time(),footer=footer);break
                assert sid in sinks
                sink=sinks[sid];assert seq==sink.next,'frame missing/reordered'
                assert initial_bytes+sum(s.bytes for s in sinks.values())+len(data)<8*GIB,'new local trace storage cap before write'
                sink.next+=1;sink.write(data)
                if time.time()-last>=5:
                    resource=resource_guard();used=previous_trace_bytes+sum(q.stat().st_size for q in (REPORT/'traces').rglob('*') if q.is_file())
                    assert used<8*GIB,'new local trace storage cap'
                    state.update(resource=resource,streams={names[i]:s.receipt() for i,s in sinks.items()},updated=time.time())
                    save(label+'-transport.json',state);last=time.time()
            state['streams']={names[i]:s.receipt() for i,s in sinks.items()};save(label+'-transport.json',state)
        except BaseException as e:
            if hasattr(e,'snapshot'):
                save(label+'-transport-guard.json',dict(error=repr(e),at=time.time(),resource=e.snapshot))
            state.update(status='failed',error=repr(e),ended=time.time())
            for s in sinks.values():s.close_part()
            state['streams']={names[i]:s.receipt() for i,s in sinks.items()};save(label+'-transport.json',state)
            p.terminate()
            try:p.wait(timeout=3)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)
            raise
        finally:
            watch_done.set()
            if auth_bytes:p.stdin.close()


if __name__=='__main__':main()
