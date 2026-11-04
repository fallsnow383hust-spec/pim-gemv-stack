import gzip
import hashlib
import io
import json
from pathlib import Path
import resource
import socket
import tempfile
import threading
import time
import unittest

from receive_stream import FRAME,read_exact
from service_transport import MAGIC,ServiceTransport


class ServiceTransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/'qwen32b-first-v1';self.root.mkdir()
        self.secret=bytes(range(32))
        assert len(self.secret)==32
        self.context=dict(controller_pid=123,invocation_id='fixture')
        self.transports=[]

    def tearDown(self):
        for t in self.transports:
            t.close();t.done.wait(2)
        self.tmp.cleanup()

    def start(self,**kwargs):
        t=ServiceTransport(self.root,time.time()+8,self.secret,self.context,**kwargs)
        self.transports.append(t);return t

    def connect(self,t,key=None):
        c=socket.create_connection(('127.0.0.1',t.endpoint['port']),timeout=3)
        c.sendall(MAGIC+(self.secret if key is None else key))
        return c

    def test_authenticated_stream_matches_payload_and_preserves_limits(self):
        payload=bytes(range(256))*1024
        (self.root/'selected.fifo').write_bytes(payload)
        limits=resource.getrlimit(resource.RLIMIT_AS)
        t=self.start()
        with self.connect(t) as c, c.makefile('rb') as inp:
            frames=[]
            while True:
                sid,seq,n,sha=FRAME.unpack(read_exact(inp,FRAME.size))
                data=read_exact(inp,n);self.assertEqual(hashlib.sha256(data).digest(),sha)
                frames.append((sid,seq,data))
                if sid==255:break
            self.assertEqual(inp.read(1),b'')
        t.finish()
        self.assertEqual(resource.getrlimit(resource.RLIMIT_AS),limits)
        hello=json.loads(frames[0][2]);footer=json.loads(frames[-1][2])
        self.assertEqual(hello['invocation_id'],'fixture')
        self.assertEqual(hello['controller_pid'],123)
        parts=[x for x in frames if x[0]==0]
        self.assertEqual([x[1] for x in parts],list(range(len(parts))))
        compressed=b''.join(x[2] for x in parts)
        self.assertEqual(gzip.decompress(compressed),payload)
        self.assertEqual(footer['streams']['selected']['plain_sha256'],hashlib.sha256(payload).hexdigest())
        self.assertEqual(footer['streams']['selected']['gzip_sha256'],hashlib.sha256(compressed).hexdigest())
        self.assertEqual(json.loads((self.root.parent/'transport-result.json').read_bytes())['status'],'complete')

    def test_wrong_token_does_not_consume_the_single_stream(self):
        (self.root/'selected.fifo').write_bytes(b'example')
        t=self.start()
        with self.connect(t,b'x'*32) as c:self.assertEqual(c.recv(1),b'')
        self.assertFalse(t.connected.is_set())
        with self.connect(t) as c:
            while c.recv(65536):pass
        t.finish()
        self.assertEqual(t.rejected,1)

    def test_disconnect_is_detected_while_capture_has_not_written(self):
        entered=threading.Event();release=threading.Event()
        def idle(root,names,out,**kwargs):
            entered.set();release.wait(3);return {}
        t=self.start(producer=idle)
        c=self.connect(t)
        self.assertTrue(entered.wait(2));c.close()
        try:
            for _ in range(30):
                try:t.check()
                except RuntimeError as e:
                    self.assertIn('disconnected',str(e));break
                time.sleep(.01)
            else:self.fail('idle disconnect was not noticed')
        finally:release.set()

    def test_no_second_reader_after_authentication(self):
        entered=threading.Event();release=threading.Event()
        def idle(root,names,out,**kwargs):
            entered.set();release.wait(3);return {}
        t=self.start(producer=idle)
        with self.connect(t):
            self.assertTrue(entered.wait(2))
            try:
                with self.assertRaises(OSError):
                    socket.create_connection(('127.0.0.1',t.endpoint['port']),timeout=.3)
            finally:release.set()
        self.assertTrue(t.done.wait(2))


if __name__=='__main__':unittest.main()
