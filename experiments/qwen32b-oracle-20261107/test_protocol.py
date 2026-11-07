"""Synthetic transport faults only. No model/trace reads or simulator execution."""
import hashlib
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib
from transport import FrameState, Receiver, HEADER, line
from prepare import render


class Protocol(unittest.TestCase):
    def test_auth_query_is_valid_remote_python(self):
        import auth_entry
        old=auth_entry.remote
        def check(code):
            self.assertNotIn(chr(0),code)
            compile(code,'<remote identity query>','exec')
            return {'status':'synthetic_only'}
        try:
            auth_entry.remote=check
            self.assertEqual(auth_entry.observe()['status'],'synthetic_only')
        finally:auth_entry.remote=old

    def test_duplicate_ack_is_exactly_once(self):
        s=FrameState();received=[];b=b'Dhello';h=hashlib.sha256(b).digest()
        self.assertTrue(s.consume(0,h,b,received.append))
        self.assertFalse(s.consume(0,h,b,received.append))
        self.assertEqual(received,[b])

    def test_reordered_corrupt_or_divergent_rejected(self):
        s=FrameState();b=b'Dhello';h=hashlib.sha256(b).digest()
        with self.assertRaises(AssertionError):s.consume(1,h,b,lambda x:None)
        with self.assertRaises(AssertionError):s.consume(0,b'x'*32,b,lambda x:None)
        s.consume(0,h,b,lambda x:None)
        new=b'Dchanged'
        with self.assertRaises(AssertionError):s.consume(0,hashlib.sha256(new).digest(),new,lambda x:None)

    def test_consumer_failure_does_not_commit(self):
        s=FrameState();b=b'Dx'
        def fail(_):raise RuntimeError('simulator rejected input')
        with self.assertRaises(RuntimeError):s.consume(0,hashlib.sha256(b).digest(),b,fail)
        self.assertEqual(s.last,-1)

    def test_disconnect_midframe_then_lost_ack_preserves_zlib(self):
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(.1)
        first=socket.create_connection(listener.getsockname());server,_=listener.accept()
        stop=threading.Event();evidence={};got=bytearray();errors=[]
        receiver=Receiver(listener,server,'synthetic','t',stop,time.monotonic()+10,evidence)
        source=b'bounded synthetic transport\n'*10000;compressed=zlib.compress(source);z=zlib.decompressobj()
        def consume(payload):
            if payload[:1]==b'D':got.extend(z.decompress(payload[1:]))
            else:self.assertTrue(z.eof)
        def run():
            try:receiver.run(consume)
            except BaseException as e:errors.append(e)
            finally:receiver.close()
        t=threading.Thread(target=run);t.start();self.assertTrue(line(first)['ready'])
        payload=b'D'+compressed;h=hashlib.sha256(payload).digest();packet=HEADER.pack(len(payload),0,h)+payload
        first.sendall(packet[:HEADER.size+5]);first.close()
        second=socket.create_connection(listener.getsockname());second.sendall(b'{"job":"synthetic","token":"t"}\n')
        self.assertEqual(line(second)['last'],-1);second.sendall(packet)
        # Consume ACK but pretend it was lost. Close and resend exactly this frame.
        self.assertEqual(line(second)['ack'],0);second.close()
        third=socket.create_connection(listener.getsockname());third.sendall(b'{"job":"synthetic","token":"t"}\n')
        self.assertEqual(line(third)['last'],0);third.sendall(packet);self.assertEqual(line(third)['ack'],0)
        end=b'E{}';third.sendall(HEADER.pack(len(end),1,hashlib.sha256(end).digest())+end)
        self.assertEqual(line(third)['ack'],1);third.close();t.join(3);listener.close()
        self.assertFalse(t.is_alive());self.assertEqual(errors,[]);self.assertEqual(bytes(got),source)
        self.assertEqual(evidence['reconnects'],2)

    def test_expired_receiver_never_consumes(self):
        a,b=socket.socketpair();r=Receiver(None,a,'x','t',threading.Event(),time.monotonic()-1,{})
        with self.assertRaises(AssertionError):r.run(lambda x:self.fail('expired input consumed'))
        a.close();b.close()

    def test_rendered_python_and_no_old_main(self):
        files=render()
        for name,b in files.items():compile(b,name,'exec')
        source=files['replay_base.py'].decode()
        self.assertNotIn('def main()',source)
        self.assertIn('END_MONO',source)
        self.assertIn('conn.run(consume)',source)
        self.assertIn("job['case']",source)


if __name__=='__main__':unittest.main(verbosity=2)
