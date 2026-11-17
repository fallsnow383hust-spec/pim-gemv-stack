"""Qwen's original BF16 tensors exposed as one read-only GGUF, with a bounded local shard cache."""
import argparse
import bisect
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPO = Path(__file__).resolve().parents[2]
WORK = REPO/'.runtime'
META = WORK/'metadata'
CACHE = WORK/'weights'
REPORT = REPO/'reports/qwen72b-sampled-20261117'
MODEL = 'Qwen2.5-72B-Instruct-bf16.gguf'
REV = '495f39366efef23836d0cfae4fbe635880d2be31'
TOTAL = 145412519312
CAP = 16 * 2**30
MODEL_URL = f'https://huggingface.co/Qwen/Qwen2.5-72B-Instruct/resolve/{REV}/'
INDEX_SHA = '6a7b6deaa09e899743f250aa1e03e417945965dea677ea14ed311a5986efa9c5'


def need(ok, why):
    if not ok:
        raise ValueError(why)


def load(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_name(path.name+'.writing')
    tmp.write_text(json.dumps(obj,indent=2)+'\n',encoding='utf-8',newline='\n')
    # Windows readers may briefly hold the previous progress file open.
    for attempt in range(12):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt==11:raise
            time.sleep(.25)


def source():
    data=(META/'source-index.json').read_bytes()
    need(hashlib.sha256(data).hexdigest()==INDEX_SHA, 'source tensor index changed')
    result=json.loads(data)
    need(result['revision']==REV and sum(s['size'] for s in result['shards'])==TOTAL,'wrong official checkpoint')
    return result


def prepare(support):
    index=source()
    for name,digest in index['files'].items():
        need(hashlib.sha256((META/name).read_bytes()).hexdigest()==digest,'changed '+name)
    tools=support/'source'
    sys.path[:0]=[str(REPO/'experiments/qwen32b-capture'),str(tools/'python-deps'),str(tools/'converter/gguf-py')]
    from convert_bounded import gguf, metadata, np
    cfg=load(META/'config.json')
    need((cfg['num_hidden_layers'],cfg['hidden_size'],cfg['intermediate_size'])==(80,8192,29568),'wrong geometry')
    header=WORK/'virtual-gguf-header.bin'
    writer=gguf.GGUFWriter(header,'qwen2')
    tok=metadata(writer,cfg,META,model_name='Qwen2.5-72B-Instruct',converter_source=tools/'converter')
    mapping=gguf.get_tensor_name_map(gguf.MODEL_ARCH.QWEN2,80)
    rows=[]
    offset=0
    for shard in index['shards']:
        for key,t in sorted(shard['tensors'].items(),key=lambda v:v[1]['data_offsets'][0]):
            name=mapping.get_name(key,try_suffixes=('.weight','.bias'))
            need(name,'missing GGUF tensor '+key)
            start,end=t['data_offsets']; f32=len(t['shape'])==1
            size=(end-start)*(2 if f32 else 1)
            need(t['dtype']=='BF16' and end-start==2*math.prod(t['shape']),'invalid BF16 extent')
            writer.add_tensor_info(name,t['shape'],np.dtype('float32' if f32 else 'uint16'),size,
                raw_dtype=gguf.GGMLQuantizationType.F32 if f32 else gguf.GGMLQuantizationType.BF16)
            rows.append(dict(name=name,shard=shard['name'],source=shard['header_bytes']+start,
                             logical=offset,size=size,f32=f32))
            offset=(offset+size+31)//32*32
    need(len({v['name'] for v in rows})==963 and len(rows)==963,'incomplete model')
    writer.write_header_to_file(); writer.write_kv_data_to_file(); writer.write_ti_data_to_file()
    writer.write_padding(writer.fout[0],writer.fout[0].tell()); writer.close()
    base=header.stat().st_size
    save(WORK/'virtual-model.json',dict(header_bytes=base,size=base+offset,tensors=rows))
    save(REPORT/'model-input.json',dict(model=MODEL,revision=REV,shards=len(index['shards']),
         source_bytes=TOTAL,cache_cap=CAP,tensor_count=len(rows),gguf_virtual_bytes=base+offset,
         header_bytes=base,header_sha256=hashlib.sha256(header.read_bytes()).hexdigest(),tokenizer=tok,
         manifest_sha256=INDEX_SHA,official_files=index['files']))


@contextmanager
def cache_lock():
    import msvcrt
    CACHE.mkdir(parents=True,exist_ok=True)
    with (CACHE/'.lock').open('a+b') as file:
        if file.tell()==0:
            file.write(b'0');file.flush()
        while True:
            file.seek(0)
            try:
                msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
                break
            except OSError:
                time.sleep(1)
        try:
            yield
        finally:
            file.seek(0);msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)


class Shards:
    def __init__(self):
        self.entries={s['name']:s for s in source()['shards']}
        self.receipts=WORK/'verified-shards'

    def reserve(self,name,remaining):
        need(shutil.disk_usage(WORK).free>=remaining+32*2**30,'local disk reserve reached')
        def used():
            return sum(p.stat().st_size for p in CACHE.iterdir() if p.is_file())
        complete=sorted((CACHE/n for n in self.entries if n!=name and (CACHE/n).is_file()),
                        key=lambda p:p.stat().st_mtime_ns)
        while used()+remaining>CAP:
            need(complete,'bounded model cache has insufficient free space')
            old=complete.pop(0)
            proof=load(self.receipts/(old.name+'.json'))
            need(old.resolve().parent==CACHE.resolve() and proof['sha256']==self.entries[old.name]['sha256']
                 and old.stat().st_size==proof['size'],'unknown file in model cache')
            old.unlink()

    def ready(self,name):
        info=self.entries[name]; path=CACHE/name; proof=self.receipts/(name+'.json')
        # One writer; all cache readers share this process. The mount never exports cache paths.
        if path.is_file():
            r=load(proof); st=path.stat()
            need(r['sha256']==info['sha256'] and st.st_size==r['size'] and
                 st.st_mtime_ns==r['mtime_ns'],'cached shard identity changed')
            return path
        part=CACHE/(name+'.part')
        pos=part.stat().st_size if part.exists() else 0
        self.reserve(name,info['size']-pos)
        h=hashlib.sha256()
        if pos:
            with part.open('rb') as f:
                for block in iter(lambda:f.read(4<<20),b''):h.update(block)
        retries=0
        with part.open('ab') as dst:
            while pos<info['size']:
                floor=pos;end=min(pos+(32<<20),info['size'])-1
                try:
                    query=f'?range={pos}-{end}'
                    if retries:
                        query+=f'&retry={int(time.time())}'
                    request=Request(MODEL_URL+name+query,headers={'Range':f'bytes={pos}-{end}','Cache-Control':'no-cache'})
                    with urlopen(request,timeout=40) as res:
                        need(res.status==206 and res.headers['Content-Range']==f"bytes {pos}-{end}/{info['size']}",
                             'invalid official range response')
                        while pos<=end:
                            b=res.read1(min(1<<20,end-pos+1))
                            if not b:raise OSError('incomplete range')
                            dst.write(b);h.update(b);pos+=len(b)
                    dst.flush()
                    save(WORK/'weights-progress.json',dict(status='downloading',shard=name,bytes=pos,total=info['size'],time=time.time()))
                    retries=0
                except (OSError,URLError) as exc:
                    if isinstance(exc,HTTPError) and exc.code not in (403,408,425,429) and exc.code<500:
                        raise
                    retries=0 if pos>floor else retries+1
                    # A temporary CDN/TLS outage must not become an mmap I/O error in a live decode.
                    dst.flush()
                    save(WORK/'weights-progress.json',dict(status='retrying',shard=name,bytes=pos,
                         retries=retries,error=type(exc).__name__,time=time.time()))
                    time.sleep(min(2**min(retries,6),60))
            dst.flush();os.fsync(dst.fileno())
        need(pos==info['size'] and h.hexdigest()==info['sha256'],'official LFS digest mismatch '+name)
        # Write proof before publishing the name, including the file identity after rename.
        st=part.stat()
        save(proof,dict(sha256=info['sha256'],size=st.st_size,mtime_ns=st.st_mtime_ns))
        part.replace(path)
        save(WORK/'weights-progress.json',dict(status='verified',shard=name,size=pos,time=time.time()))
        return path


class Model:
    def __init__(self):
        spec=load(WORK/'virtual-model.json')
        self.header=(WORK/'virtual-gguf-header.bin').read_bytes();self.rows=spec['tensors']
        self.base=len(self.header);self.size=spec['size'];self.shards=Shards()
        self.starts=[self.base+t['logical'] for t in self.rows]
        self.current_name=None; self.current_file=None

    def close(self):
        if self.current_file is not None:self.current_file.close()

    def read(self,offset,length):
        import numpy as np
        need(0<=offset and 0<=length<=4<<20,'invalid model read')
        limit=min(offset+length,self.size);parts=[]
        if offset<min(limit,self.base):
            end=min(limit,self.base);parts.append(self.header[offset:end]);offset=end
        while offset<limit:
            i=bisect.bisect_right(self.starts,offset)-1;t=self.rows[i];within=offset-self.starts[i]
            if within>=t['size']:
                end=min(limit,self.starts[i+1] if i+1<len(self.starts) else self.size)
                parts.append(bytes(end-offset));offset=end;continue
            n=min(limit-offset,t['size']-within)
            if self.current_name!=t['shard']:
                self.close()
                with cache_lock(): self.current_file=self.shards.ready(t['shard']).open('rb')
                self.current_name=t['shard']
            f=self.current_file
            if t['f32']:
                begin=within//4;end=(within+n+3)//4
                f.seek(t['source']+begin*2);b=f.read((end-begin)*2)
                data=(np.frombuffer(b,dtype='<u2').astype('<u4')<<16).tobytes()[within%4:within%4+n]
            else:
                f.seek(t['source']+within);data=f.read(n)
            need(len(data)==n,'short underlying tensor');parts.append(data);offset+=n
        return b''.join(parts)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=('prepare','prime'))
    parser.add_argument('--support',type=Path)
    args=parser.parse_args()
    if args.mode=='prepare':prepare(args.support)
    else:
        with cache_lock():
            store=Shards()
            print(store.ready(next(iter(store.entries))))
