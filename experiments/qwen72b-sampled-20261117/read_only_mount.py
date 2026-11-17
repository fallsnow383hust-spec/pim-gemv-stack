"""Serve only the virtual GGUF over an outbound SSH session using read-only SFTP v3."""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import time
from model_store import MODEL, WORK, REPORT, Model, load, need, save

REMOTE='/tmp/pim-qwen72b-sampled-20261117'
U32=struct.Struct('!I')
U64=struct.Struct('!Q')
DIR_HANDLE=b'directory'
FILE_HANDLE=b'model'
STAMP=1794873600


def string(data):
    return U32.pack(len(data))+data


def getstring(data, start=0):
    n=U32.unpack_from(data,start)[0]
    need(start+4+n<=len(data),'incomplete SFTP string')
    return data[start+4:start+4+n],start+4+n


def attributes(isdir, size=0):
    # Size, permissions and stable access/modification times.
    return U32.pack(13)+U64.pack(size)+U32.pack((stat.S_IFDIR|0o555) if isdir else (stat.S_IFREG|0o444))+struct.pack('!II',STAMP,STAMP)


class Sftp:
    def __init__(self,model,name):
        self.model=model;self.name=name.encode();self.listed=False;self.bytes=0;self.reads=0

    def path(self,data):
        path,_=getstring(data)
        if path in (b'.',b'/',b'',b'/.'):return 'root'
        if path in (self.name,b'/'+self.name,b'./'+self.name):return 'file'
        return None

    def answer(self,packet):
        msg=packet[0]
        if msg==1:
            need(len(packet)>=5 and U32.unpack_from(packet,1)[0]>=3,'unsupported SFTP version')
            return b'\x02'+U32.pack(3)
        rid=packet[1:5];data=packet[5:]
        def reply(kind,body):return bytes([kind])+rid+body
        def status(n):return reply(101,U32.pack(n)+string(b'')+string(b''))
        def name(out,attr):return string(out)+string(out)+attr
        if msg in (7,17):  # LSTAT / STAT
            kind=self.path(data)
            return reply(105,attributes(kind=='root',self.model.size if kind=='file' else 0)) if kind else status(2)
        if msg==16:  # REALPATH
            kind=self.path(data)
            if not kind:return status(2)
            return reply(104,U32.pack(1)+name(b'/' if kind=='root' else b'/'+self.name,attributes(kind=='root',0 if kind=='root' else self.model.size)))
        if msg==3:  # OPEN
            path,pos=getstring(data)
            if self.path(data)!='file':return status(2)
            if U32.unpack_from(data,pos)[0]!=1:return status(3)
            return reply(102,string(FILE_HANDLE))
        if msg==11:  # OPENDIR
            if self.path(data)!='root':return status(2)
            self.listed=False;return reply(102,string(DIR_HANDLE))
        if msg in (4,5,8,12):
            handle,pos=getstring(data)
            if handle not in (FILE_HANDLE,DIR_HANDLE):return status(4)
            if msg==4:return status(0)
            if msg==8:return reply(105,attributes(handle==DIR_HANDLE,self.model.size if handle==FILE_HANDLE else 0))
            if msg==12 and handle==DIR_HANDLE:
                if self.listed:return status(1)
                self.listed=True
                return reply(104,U32.pack(3)+name(b'.',attributes(True))+name(b'..',attributes(True))+name(self.name,attributes(False,self.model.size)))
            if msg==5 and handle==FILE_HANDLE:
                offset,length=struct.unpack_from('!QI',data,pos)
                if offset>=self.model.size:return status(1)
                content=self.model.read(offset,min(length,1<<20)); self.bytes+=len(content);self.reads+=1
                return reply(103,string(content)) if content else status(1)
            return status(4)
        return status(8)


def read_exact(channel,n):
    buf=bytearray()
    while len(buf)<n:
        part=channel.read(n-len(buf))
        if not part:break
        buf.extend(part)
    return bytes(buf)


class Fixture:
    size=19*4096+173
    def read(self,off,n):
        return bytes(((i*37+11)&255) for i in range(off,min(off+n,self.size)))
    def close(self):pass


def ssh(identity):
    return ['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes',
            '-o','ServerAliveInterval=30','-o','ServerAliveCountMax=4','-i',str(identity),'pim-server']


class AcceptedTrace:
    def __init__(self):
        path=WORK/'selected.jsonl.zst'
        receipt_path=REPORT/'capture-receipt.json'
        while not (path.exists() and receipt_path.is_file()):
            need(not (WORK/'trace-receiver-failure.json').exists(),'trace receiver failed')
            time.sleep(10)
        receipt=load(receipt_path)
        need(receipt['status']=='capture_complete' and path.stat().st_size==receipt['archive']['bytes'],'unaccepted trace')
        self.file=path.open('rb')
        self.size=path.stat().st_size

    def read(self,offset,length):
        self.file.seek(offset)
        return self.file.read(min(length,self.size-offset))

    def close(self):
        self.file.close()


def mount(identity, fixture=False, trace=False):
    if trace:
        slot,model,name='trace-mount',AcceptedTrace(),'selected.jsonl.zst'
    elif fixture:
        slot,model,name='mount-gate',Fixture(),'gate.bin'
    else:
        slot,model,name='model',Model(),MODEL
    server=Sftp(model,name)
    # sshfs stays in the foreground and speaks only SFTP on this SSH channel. No TCP listener.
    proc=subprocess.Popen([*ssh(identity),f'exec {REMOTE}/tool/usr/bin/sshfs -f -o passive,ro,default_permissions,fsname=qwen72b-readonly :/ {REMOTE}/{slot}'],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=sys.stderr.buffer)
    state=WORK/(slot+'-bridge.json'); tick=0
    try:
        while prefix:=read_exact(proc.stdout,4):
            need(len(prefix)==4,'short SFTP packet header');n=U32.unpack(prefix)[0];need(0<n<=2**20,'SFTP request limit')
            packet=read_exact(proc.stdout,n);need(len(packet)==n,'short SFTP packet')
            reply=server.answer(packet);proc.stdin.write(U32.pack(len(reply))+reply);proc.stdin.flush()
            if time.monotonic()>=tick:
                save(state,dict(status='serving',pid=os.getpid(),ssh_pid=proc.pid,bytes=server.bytes,reads=server.reads,time=time.time()))
                tick=time.monotonic()+5
        rc=proc.wait();need(rc==0,'SSHFS ended '+str(rc))
        save(state,dict(status='unmounted',time=time.time(),reads=server.reads,bytes=server.bytes))
    finally:
        model.close();proc.stdin.close();proc.stdout.close()
        if proc.poll() is None:proc.terminate();proc.wait()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--identity',type=Path,required=True)
    choice=p.add_mutually_exclusive_group()
    choice.add_argument('--fixture',action='store_true')
    choice.add_argument('--trace',action='store_true')
    a=p.parse_args();mount(a.identity,a.fixture,a.trace)
