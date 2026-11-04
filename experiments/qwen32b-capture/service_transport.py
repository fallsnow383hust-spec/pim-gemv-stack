"""Serve the existing FIFO frames inside the capture service; SSH only forwards."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import select
import socket
import threading
import time

MAGIC=b'Q32S1'


def ssh_forward_command(port):
    assert isinstance(port,int) and 1024<=port<=65535
    return ['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15',
            '-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3',
            '-o','ExitOnForwardFailure=yes','-i',
            'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server',
            '-W',f'127.0.0.1:{port}','pim-server']


class ServiceTransport:
    def __init__(self,root,deadline,secret,context,*,producer=None):
        from stream_bridge import stream_to
        assert len(secret)==32 and deadline>time.time()
        self.root=Path(root);self.deadline=deadline;self.secret=secret
        self.context=dict(context,transport='service-loopback-v1',
                          token_sha256=hashlib.sha256(secret).hexdigest())
        self.producer=producer or stream_to
        self.done=threading.Event();self.connected=threading.Event()
        self.error=None;self.connection=None;self.rejected=0
        self.listener=socket.socket()
        self.listener.bind(('127.0.0.1',0));self.listener.listen(1);self.listener.settimeout(1)
        self.endpoint=dict(self.context,address='127.0.0.1',port=self.listener.getsockname()[1],
                           deadline=deadline,created=time.time())
        self.write('transport-listener.json',self.endpoint,exclusive=True)
        self.thread=threading.Thread(target=self.serve,daemon=True,name='selected-transport')
        self.thread.start()

    def write(self,name,value,*,exclusive=False):
        p=self.root.parent/name
        data=(json.dumps(value,indent=2)+'\n').encode()
        if exclusive:
            with p.open('xb') as out:out.write(data)
        else:
            tmp=p.with_name(p.name+f'.{threading.get_ident()}.tmp')
            tmp.write_bytes(data);tmp.replace(p)

    def serve(self):
        conn=None
        try:
            while time.time()<self.deadline:
                try:conn,_=self.listener.accept()
                except socket.timeout:continue
                conn.settimeout(min(5,max(.1,self.deadline-time.time())))
                auth=bytearray()
                try:
                    while len(auth)<37:
                        data=conn.recv(37-len(auth))
                        if not data:break
                        auth.extend(data)
                except (OSError,socket.timeout):pass
                if hmac.compare_digest(bytes(auth),MAGIC+self.secret):break
                conn.close();conn=None;self.rejected+=1
            if conn is None:raise TimeoutError('transport admission deadline')
            self.listener.close()
            self.connection=conn;conn.settimeout(45);self.connected.set()
            self.write('transport-connected.json',dict(self.endpoint,at=time.time(),rejected=self.rejected),exclusive=True)
            with conn.makefile('wb',buffering=65536) as out:
                streams=self.producer(self.root,['selected'],out,handshake_context=self.context)
            if self.error:raise RuntimeError(self.error)
            self.write('transport-result.json',dict(status='complete',at=time.time(),streams=streams),exclusive=True)
        except BaseException as e:
            self.error=repr(e)
            self.write('transport-result.json',dict(status='failed',error=self.error,at=time.time()),exclusive=True)
        finally:
            self.done.set()
            if conn is not None:conn.close()
            self.listener.close()

    def check(self):
        if self.error:raise RuntimeError('service transport: '+self.error)
        if time.time()>=self.deadline:raise TimeoutError('transport absolute deadline')
        if self.connected.is_set() and not self.done.is_set():
            conn=self.connection
            try:
                ready,_,_=select.select([conn],[],[],0)
                if ready:
                    b=conn.recv(1,socket.MSG_PEEK)
                    self.error='transport peer disconnected' if not b else 'unexpected transport input'
                    raise RuntimeError(self.error)
            except (OSError,ValueError):
                if not self.done.is_set():raise

    def finish(self):
        if not self.done.wait(min(30,max(0,self.deadline-time.time()))):
            raise TimeoutError('transport did not finish after capture')
        self.check()

    def close(self):
        try:self.listener.close()
        except OSError:pass
        if self.connection is not None and not self.done.is_set():
            try:self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:pass
