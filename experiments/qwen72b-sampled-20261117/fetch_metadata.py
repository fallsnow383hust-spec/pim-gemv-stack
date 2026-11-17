"""Fetch only small official files and safetensors headers at the pinned revision."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import struct
from urllib.request import Request, urlopen
from model_store import WORK, META, REV, TOTAL, INDEX_SHA, MODEL_URL, need

REPO_ID = 'Qwen/Qwen2.5-72B-Instruct'
METADATA = ('config.json','model.safetensors.index.json','tokenizer.json',
            'tokenizer_config.json','generation_config.json')


def get(url, headers=None, limit=16<<20):
    for attempt in range(3):
        try:
            with urlopen(Request(url,headers=headers or {}),timeout=35) as response:
                body=response.read(limit+1)
                need(len(body)<=limit,'unexpected metadata size')
                return response.status,response.headers,body
        except OSError:
            if attempt==2: raise


def metadata_file(name):
    _,_,body=get(MODEL_URL+name)
    (META/name).write_bytes(body)
    return name,hashlib.sha256(body).hexdigest()


def tensor_directory(entry):
    name=entry['path']
    def read_range(start,end,label):
        status,headers,body=get(MODEL_URL+name+'?download=true&part='+label,
            {'Range':f'bytes={start}-{end}','Cache-Control':'no-cache'},limit=end-start+1)
        need(status==206 and headers.get('Content-Range')==f"bytes {start}-{end}/{entry['size']}"
             and len(body)==end-start+1,'incorrect tensor header range')
        return body

    prefix=read_range(0,7,'sz')
    length=struct.unpack('<Q',prefix)[0]
    need(0<length<=1<<20,'invalid header length')
    raw=read_range(8,7+length,'hdr'+str(length))
    items=json.loads(raw)
    tensors=sorted(((n,t) for n,t in items.items() if n!='__metadata__'),key=lambda pair:pair[1]['data_offsets'][0])
    offset=0
    for _,tensor in tensors:
        start,end=tensor['data_offsets']
        need(start==offset and tensor['dtype']=='BF16' and math.prod(tensor['shape'])*2==end-start,'invalid tensor extent')
        offset=end
    need(8+length+offset==entry['size'],'invalid source shard length')
    return dict(name=name,size=entry['size'],sha256=entry['lfs']['oid'],header_bytes=8+length,
                header_sha256=hashlib.sha256(prefix+raw).hexdigest(),tensors=dict(tensors))


def main():
    WORK.mkdir(exist_ok=True)
    (WORK/'.gitignore').write_text('*\n')
    META.mkdir(exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        files=dict(pool.map(metadata_file,METADATA))
    _,_,raw=get('https://huggingface.co/api/models/'+REPO_ID+'/tree/'+REV)
    entries=[item for item in json.loads(raw) if item['path'].endswith('.safetensors')]
    need(len(entries)==37 and sum(x['size'] for x in entries)==TOTAL,'wrong checkpoint revision or size')
    with ThreadPoolExecutor(5) as pool:
        shards=list(pool.map(tensor_directory,entries))
    names={name:shard['name'] for shard in shards for name in shard['tensors']}
    need(len(names)==963 and names==json.loads((META/'model.safetensors.index.json').read_bytes())['weight_map'],
         'incomplete official weight index')
    manifest=dict(repo=REPO_ID,revision=REV,files=files,shards=shards)
    content=(json.dumps(manifest,separators=(',',':'))+'\n').encode()
    need(hashlib.sha256(content).hexdigest()==INDEX_SHA,'source-index digest mismatch')
    (META/'source-index.json').write_bytes(content)
    print(f'{len(shards)} shards, {len(names)} tensors, header manifest {INDEX_SHA}')


if __name__=='__main__':main()
