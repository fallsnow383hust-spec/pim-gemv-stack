"""One acknowledged compressed frame in flight, reconnect without replaying input.

Only network failures reconnect. A failed simulator, service restart, divergent
frame, expired deadline or exhausted reconnect allowance terminates the case.
No disk spool, persistent trace, or checkpoint-based simulator restart exists.
"""
import hashlib
import hmac
import json
import queue
import socket
import struct
import subprocess
import threading
import time

MAX_FRAME = 65536
TIMEOUT = 180
MAX_RECONNECTS = 3
HEADER = struct.Struct('!IQ32s')


def line(sock):
    b = bytearray()
    while not b.endswith(b'\n'):
        x = sock.recv(1)
        if not x:
            raise EOFError('connection ended during handshake')
        b.extend(x)
        assert len(b) < 2048
    return json.loads(b)


def exact(sock, n):
    b = bytearray()
    while len(b) < n:
        x = sock.recv(n - len(b))
        if not x:
            raise EOFError('partial frame; no bytes consumed by simulator')
        b.extend(x)
    return bytes(b)


class FrameState:
    def __init__(self):
        self.last = -1
        self.digest = None

    def consume(self, seq, digest, payload, consume):
        assert hashlib.sha256(payload).digest() == digest, 'frame hash mismatch'
        if seq == self.last:
            assert digest == self.digest, 'different retransmission'
            return False
        assert seq == self.last + 1, 'noncontiguous frame'
        consume(payload)
        self.last, self.digest = seq, digest
        return True


class Receiver:
    def __init__(self, listener, conn, job, token, stop, deadline, evidence):
        self.listener, self.conn = listener, conn
        self.job, self.token, self.stop, self.deadline = job, token, stop, deadline
        self.evidence = evidence
        self.state = FrameState()
        self.reconnects = 0
        self.done = False

    def ready(self):
        self.conn.settimeout(TIMEOUT)
        self.conn.sendall(json.dumps(dict(ready=True, last=self.state.last)).encode() + b'\n')

    def replacement(self):
        self.conn.close()
        self.reconnects += 1
        assert self.reconnects <= MAX_RECONNECTS, 'transport reconnect limit'
        until = min(time.monotonic() + TIMEOUT, self.deadline)
        while not self.stop.is_set() and time.monotonic() < until:
            try:
                c, _ = self.listener.accept()
            except socket.timeout:
                continue
            c.settimeout(15)
            req = line(c)
            assert req['job'] == self.job and hmac.compare_digest(req['token'], self.token)
            self.conn = c
            self.ready()
            return
        raise TimeoutError('same live case did not reconnect in time')

    def run(self, consume):
        self.ready()
        while not self.done:
            assert not self.stop.is_set() and time.monotonic() < self.deadline
            try:
                n, seq, digest = HEADER.unpack(exact(self.conn, HEADER.size))
                assert 0 < n <= MAX_FRAME + 1
                payload = exact(self.conn, n)
            except (OSError, EOFError):
                self.replacement()
                continue
            # Consumer errors are fatal. Never mistake them for network errors.
            self.state.consume(seq, digest, payload, consume)
            self.done = payload[:1] == b'E'
            try:
                self.conn.sendall(json.dumps(dict(ack=seq, sha256=digest.hex())).encode() + b'\n')
            except OSError:
                # Final-frame ACK may be recovered by the persisted producer
                # receipt. Other frames reconnect to this exact FrameState.
                if not self.done:
                    self.replacement()
        self.evidence.update(frames=self.state.last + 1, reconnects=self.reconnects,
                             last_sha256=self.state.digest.hex(), max_inflight_bytes=MAX_FRAME + 1)

    def shutdown(self, *_):
        try:
            self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def close(self):
        self.conn.close()


class Sender:
    def __init__(self, command, request, log, deadline, creationflags=0):
        self.command, self.request, self.log = command, request, log
        self.deadline, self.creationflags = deadline, creationflags
        self.p = None
        self.seq, self.reconnects = 0, 0
        self.exits = []

    def readline(self):
        q = queue.Queue(maxsize=1)
        def reader():
            try:
                q.put(self.p.stdout.readline(4096))
            except BaseException as e:
                q.put(e)
        threading.Thread(target=reader, daemon=True).start()
        value = q.get(timeout=max(.1, min(TIMEOUT, self.deadline - time.time())))
        if isinstance(value, BaseException):
            raise value
        if not value:
            raise EOFError('SSH closed before ACK')
        return json.loads(value)

    def connect(self):
        assert time.time() < self.deadline
        self.p = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self.log, creationflags=self.creationflags)
        self.p.stdin.write(json.dumps(self.request).encode() + b'\n')
        self.p.stdin.flush()
        r = self.readline()
        assert r.get('ready') and r['last'] in (self.seq - 1, self.seq), 'server state changed'

    def close(self):
        if self.p is None:
            return
        if self.p.poll() is None:
            self.p.terminate()
        try:
            self.p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait(timeout=5)
        self.exits.append(self.p.returncode)
        self.p.stdin.close()
        self.p.stdout.close()
        self.p = None

    def send(self, payload):
        assert 0 < len(payload) <= MAX_FRAME + 1
        digest = hashlib.sha256(payload).digest()
        frame = HEADER.pack(len(payload), self.seq, digest) + payload
        while True:
            try:
                if self.p is None:
                    self.connect()
                self.p.stdin.write(frame)
                self.p.stdin.flush()
                r = self.readline()
                assert r == dict(ack=self.seq, sha256=digest.hex()), 'invalid ACK'
                self.seq += 1
                return
            except (OSError, EOFError, queue.Empty):
                self.close()
                if payload[:1] == b'E':
                    # Caller must independently match complete producer SHA/counts
                    # and validated result; this is never taken as success itself.
                    return
                self.reconnects += 1
                assert self.reconnects <= MAX_RECONNECTS and time.time() < self.deadline
