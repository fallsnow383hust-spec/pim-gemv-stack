"""Independent bounded GGUF header audit. Never maps or reads tensor payloads."""
import hashlib
import json
import math
import struct
import time
from local_common import REPORT,guard,save,single_cpu


class Reader:
    def __init__(self,f):self.f=f
    def take(self,n):
        assert 0<=n<=16*1024*1024
        b=self.f.read(n);assert len(b)==n,'truncated GGUF header'
        assert self.f.tell()<=32*1024*1024,'GGUF header bound'
        return b
    def number(self,fmt):return struct.unpack('<'+fmt,self.take(struct.calcsize('<'+fmt)))[0]
    def string(self):return self.take(self.number('Q')).decode('utf-8')
    def value(self,t):
        if t==8:return self.string()
        if t==9:
            subtype=self.number('I');n=self.number('Q');assert n<=1000000 and subtype!=9
            return [self.value(subtype) for _ in range(n)]
        return self.number({0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}[t])


def inspect(path):
    with path.open('rb') as f:
        r=Reader(f);assert r.take(4)==b'GGUF' and r.number('I')==3
        nt=r.number('Q');nk=r.number('Q');assert nt<=1000 and nk<=1000
        meta={}
        for _ in range(nk):
            key=r.string();assert key not in meta;meta[key]=r.value(r.number('I'))
        tensors=[];seen=set()
        for _ in range(nt):
            name=r.string();assert name not in seen;seen.add(name)
            ndim=r.number('I');assert ndim in (1,2)
            shape=[r.number('Q') for _ in range(ndim)];typ=r.number('I');offset=r.number('Q')
            assert typ in (0,30) and all(x>0 for x in shape)
            tensors.append(dict(name=name,shape=shape,type=typ,offset=offset,bytes=math.prod(shape)*(4 if typ==0 else 2)))
        alignment=meta.get('general.alignment',32);assert alignment==32
        base=(f.tell()+31)//32*32;end=0
        for t in tensors:
            assert t['offset']==(end+31)//32*32,'noncontiguous or overlapping tensor offsets'
            t['file_offset']=base+t['offset'];end=t['offset']+t['bytes']
        assert base+(end+31)//32*32==path.stat().st_size,'GGUF file length mismatch'
        f.seek(0);header_sha=hashlib.sha256(f.read(base)).hexdigest()
    return meta,tensors,header_sha,base


class PayloadAudit:
    """Verify every new tensor during the already-required upload read."""
    def __init__(self,tensors):self.tensors=tensors;self.index=0;self.offset=0;self.digest=hashlib.sha256()
    def feed(self,data):
        position=self.offset;limit=position+len(data)
        while self.index<len(self.tensors):
            t=self.tensors[self.index];begin=t['file_offset'];end=begin+t['bytes']
            if begin>=limit:break
            a=max(begin,position);b=min(end,limit)
            if a<b:self.digest.update(memoryview(data)[a-position:b-position])
            if end>limit:break
            assert self.digest.hexdigest()==t['expected_payload_sha256'],('tensor payload SHA',t['name'])
            self.index+=1;self.digest=hashlib.sha256()
        self.offset=limit
    def finish(self):assert self.index==len(self.tensors),'missing tensor payloads'


def main():
    single_cpu();guard()
    state=json.loads((REPORT/'conversion-state.json').read_text());assert state['status']=='complete'
    path=REPORT/'inputs/Qwen2.5-32B-Instruct-bf16.gguf'
    meta,tensors,header_sha,base=inspect(path)
    expected={'general.architecture':'qwen2','qwen2.block_count':64,'qwen2.context_length':32768,
        'qwen2.embedding_length':5120,'qwen2.feed_forward_length':27648,'qwen2.attention.head_count':40,
        'qwen2.attention.head_count_kv':8,'qwen2.rope.freq_base':1000000.0,'tokenizer.ggml.model':'gpt2',
        'tokenizer.ggml.pre':'qwen2','tokenizer.ggml.eos_token_id':151645}
    for k,v in expected.items():assert meta[k]==v,(k,meta.get(k),v)
    assert math.isclose(meta['qwen2.attention.layer_norm_rms_epsilon'],1e-6,rel_tol=1e-6)
    assert len(meta['tokenizer.ggml.tokens'])==len(meta['tokenizer.ggml.token_type'])==152064
    assert len(tensors)==len(state['tensors'])==771
    contract={}
    for name,shape in [('token_embd.weight',[5120,152064]),('output.weight',[5120,152064]),('output_norm.weight',[5120])]:contract[name]=shape
    per_layer={'attn_q.weight':[5120,5120],'attn_k.weight':[5120,1024],'attn_v.weight':[5120,1024],
        'attn_output.weight':[5120,5120],'ffn_gate.weight':[5120,27648],'ffn_up.weight':[5120,27648],
        'ffn_down.weight':[27648,5120],'attn_q.bias':[5120],'attn_k.bias':[1024],'attn_v.bias':[1024],
        'attn_norm.weight':[5120],'ffn_norm.weight':[5120]}
    for layer in range(64):
        for name,shape in per_layer.items():contract[f'blk.{layer}.{name}']=shape
    assert len(contract)==771 and set(contract)=={t['name'] for t in tensors}
    byname={t['name']:t for t in state['tensors']}
    for t in tensors:
        p=byname[t['name']];assert t['shape']==contract[t['name']]==p['shape'][::-1]
        assert t['type']==(0 if len(t['shape'])==1 else 30)
        assert t['bytes']==p['output_bytes'];t['expected_payload_sha256']=p['output_sha256']
    assert sum(len(t['shape'])==2 for t in tensors)==450 # embedding plus 449 GEMV matrices
    result=dict(status='passed',at=time.time(),metadata=expected,tensors=tensors,header_bytes=base,header_sha256=header_sha,
        model_bytes=path.stat().st_size(),model_sha256=state['gguf_sha256'],gemv_per_token=449,
        scope='independent binary header, fixed architecture/precision/shapes/offsets; payload SHAs checked during transfer',resource=guard())
    save('gguf-independent-header.json',result)
    print(json.dumps({k:result[k] for k in ['status','model_bytes','model_sha256','gemv_per_token','header_bytes']}))


if __name__=='__main__':
    try:main()
    except BaseException as e:save('gguf-header-failure.json',dict(error=repr(e),at=time.time()));raise
