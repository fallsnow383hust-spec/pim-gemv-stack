"""Bounded frame header and payload parsing, shared by receiver and protocol gate."""
import struct


def receive_part(source,dest,offset,total,digest,progress):
    header=bytearray()
    while len(header)<16:
        b=source.read(16-len(header))
        if not b:break
        header.extend(b)
    if len(header)!=16:return offset
    assert struct.unpack('!QQ',header)==(offset,total),'upload offset/size mismatch'
    while offset<total:
        b=source.read(min(1024*1024,total-offset))
        if not b:break
        n=dest.write(b);assert n==len(b),'short model disk write'
        digest.update(b);offset+=len(b);progress(offset)
    if offset==total:assert not source.read(1),'extra bytes after model'
    return offset
