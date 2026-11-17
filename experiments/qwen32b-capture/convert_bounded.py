"""Pinned Qwen2 BF16 -> GGUF using bounded copies, no torch/model allocation.

The pinned Qwen2Model.modify_tensors only maps names (fusion disabled). The
base converter keeps 2D weights BF16 and promotes 1D bias/norm to F32. This
specialized implementation rejects other architectures/dtypes/shapes.
"""
import ast
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import struct
import sys
import time
from local_common import ROOT, REPORT, GIB, guard, save, single_cpu

SOURCE = REPORT/'source/converter'
sys.path[:0] = [str(REPORT/'source/python-deps'), str(SOURCE/'gguf-py')]
import numpy as np
import gguf
from tokenizers import Tokenizer

BLOCK = 8*1024*1024


def transform(data, f32):
    words = np.frombuffer(data, dtype='<u2')
    if np.any((words & 0x7f80) == 0x7f80):
        raise ValueError('nonfinite BF16 weight; preserve evidence, no silent canonicalization')
    return (words.astype('<u4') << 16).tobytes() if f32 else data


def header(path):
    with path.open('rb') as f:
        prefix = f.read(8); n = struct.unpack('<Q', prefix)[0]
        assert 0 < n < 1024*1024
        raw = f.read(n); assert len(raw) == n
    obj=json.loads(raw); tensors=[]; end=0
    for name, info in sorted(((k,v) for k,v in obj.items() if k!='__metadata__'), key=lambda kv:kv[1]['data_offsets'][0]):
        a,b=info['data_offsets'];shape=info['shape']
        assert info['dtype']=='BF16' and len(shape) in (1,2) and all(x>0 for x in shape)
        assert a==end and b-a==math.prod(shape)*2
        tensors.append(dict(source_name=name, shape=shape, begin=8+n+a, end=8+n+b));end=b
    assert 8+n+end==path.stat().st_size
    return prefix+raw,tensors


def tokenizer_metadata(writer, inputs, config, *, converter_source=None):
    # Execute only the pinned converter's fingerprint function, without importing torch.
    tree=ast.parse(((converter_source or SOURCE)/'conversion/base.py').read_text(encoding='utf-8'))
    methods=[next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
             for name in ['get_vocab_base_pre','does_token_look_special']]
    module=ast.Module(body=methods,type_ignores=[]);ast.fix_missing_locations(module)
    env={'sha256':hashlib.sha256,'logger':logging.getLogger('tokenizer-gate')}
    exec(compile(module,str(SOURCE/'conversion/base.py'),'exec'),env)
    tokenizer=Tokenizer.from_file(str(inputs/'tokenizer.json'))
    class Adapter:
        def encode(self,text):return tokenizer.encode(text,add_special_tokens=True).ids
    pre=env['get_vocab_base_pre'](None,Adapter());assert pre=='qwen2'
    vocab=tokenizer.get_vocab(with_added_tokens=True);reverse={v:k for k,v in vocab.items()}
    assert len(reverse)==len(vocab) and max(reverse)<config['vocab_size']
    added=tokenizer.get_added_tokens_decoder();tokens=[];types=[]
    for i in range(config['vocab_size']):
        if i not in reverse:tokens.append(f'[PAD{i}]');types.append(gguf.TokenType.UNUSED);continue
        token=reverse[i]
        if i in added:
            a=added[i]
            assert tokenizer.encode(token,add_special_tokens=False).ids==[i]
            if not a.normalized:
                token=tokenizer.decode(tokenizer.encode(token,add_special_tokens=False).ids,skip_special_tokens=False)
            if a.special or env['does_token_look_special'](None,token):
                types.append(gguf.TokenType.CONTROL)
            else:
                token=token.replace('\u2581',' ');types.append(gguf.TokenType.USER_DEFINED)
        else:types.append(gguf.TokenType.NORMAL)
        tokens.append(token)
    writer.add_tokenizer_model('gpt2');writer.add_tokenizer_pre(pre)
    writer.add_token_list(tokens);writer.add_token_types(types)
    special=gguf.SpecialVocab(inputs,load_merges=True);special.add_to_gguf(writer)
    assert special.special_token_ids['eos']==config['eos_token_id']
    return dict(pre=pre,vocab_size=len(tokens),normal_tokens=sum(int(t)==1 for t in types),special_ids=special.special_token_ids)


def metadata(writer,config,inputs, *, model_name='Qwen2.5-32B-Instruct', converter_source=None):
    assert config['architectures']==['Qwen2ForCausalLM'] and config['torch_dtype']=='bfloat16'
    assert not config['tie_word_embeddings'] and not config['use_sliding_window']
    writer.add_name(model_name)
    writer.add_file_type(gguf.LlamaFileType.MOSTLY_BF16)
    writer.add_quantization_version(gguf.GGML_QUANT_VERSION)
    for method,key in [('add_block_count','num_hidden_layers'),('add_context_length','max_position_embeddings'),
                       ('add_embedding_length','hidden_size'),('add_feed_forward_length','intermediate_size'),
                       ('add_head_count','num_attention_heads'),('add_head_count_kv','num_key_value_heads'),
                       ('add_rope_freq_base','rope_theta'),('add_layer_norm_rms_eps','rms_norm_eps')]:
        getattr(writer,method)(config[key])
    return tokenizer_metadata(writer,inputs,config,converter_source=converter_source)


class HashingFile:
    def __init__(self, stream, initial):self.stream=stream;self.digest=hashlib.sha256(initial)
    def write(self,data):
        n=self.stream.write(data)
        assert n==len(data);self.digest.update(data);return n
    def __getattr__(self,key):return getattr(self.stream,key)


def convert():
    single_cpu();guard();started=time.time()
    source=REPORT/'downloads';inputs=REPORT/'inputs'
    download=json.loads((REPORT/'download-state.json').read_text());assert download['status']=='complete'
    config=json.loads((inputs/'config.json').read_text());assert config['num_hidden_layers']==64
    idx=json.loads((inputs/'model.safetensors.index.json').read_text())['weight_map']
    names=gguf.get_tensor_name_map(gguf.MODEL_ARCH.QWEN2,64)
    plan=[];shard_headers={};seen=set()
    for shard in sorted(set(idx.values())):
        h,ts=header(source/shard);shard_headers[shard]=h
        for t in ts:
            n=t['source_name'];assert n not in seen and idx[n]==shard;seen.add(n)
            out=names.get_name(n,try_suffixes=('.weight','.bias'));assert out
            f32=len(t['shape'])==1 or out.endswith('_norm.weight')
            plan.append(dict(**t,shard=shard,name=out,f32=f32,output_bytes=(t['end']-t['begin'])*(2 if f32 else 1)))
    assert seen==set(idx) and len(plan)==771
    output=inputs/'Qwen2.5-32B-Instruct-bf16.gguf';part=output.with_suffix('.gguf.part')
    assert not output.exists() and not part.exists(), 'conversion is single-run; inspect partial before recovery'
    writer=gguf.GGUFWriter(part,'qwen2')
    tokmeta=metadata(writer,config,inputs)
    for t in plan:
        dtype=gguf.GGMLQuantizationType.F32 if t['f32'] else gguf.GGMLQuantizationType.BF16
        writer.add_tensor_info(t['name'],t['shape'],np.dtype('float32' if t['f32'] else 'uint16'),t['output_bytes'],raw_dtype=dtype)
    writer.write_header_to_file()
    with part.open('rb') as f:initial=f.read()
    assert len(initial)==24
    hashed=HashingFile(writer.fout[0],initial);writer.fout[0]=hashed
    writer.write_kv_data_to_file();writer.write_ti_data_to_file()
    state=dict(status='running',started=started,tensors_done=0,tokenizer=tokmeta,block_bytes=BLOCK,tensors=[])
    save('conversion-state.json',state)
    try:
        for shard in sorted(shard_headers):
            source_hash=hashlib.sha256(shard_headers[shard])
            with (source/shard).open('rb') as f:
                for t in (x for x in plan if x['shard']==shard):
                    f.seek(t['begin']);left=t['end']-t['begin'];ih=hashlib.sha256();oh=hashlib.sha256()
                    writer.write_padding(hashed,hashed.tell())
                    while left:
                        guard();assert time.time()-started < 6*3600,'conversion 6h deadline'
                        b=f.read(min(left,BLOCK));assert b
                        source_hash.update(b);ih.update(b);left-=len(b)
                        out=transform(b,t['f32']);hashed.write(out);oh.update(out)
                    writer.write_padding(hashed,t['output_bytes'])
                    state['tensors'].append(dict(**t,input_sha256=ih.hexdigest(),output_sha256=oh.hexdigest()))
                    state.update(tensors_done=len(state['tensors']),bytes_written=hashed.tell(),resource=guard(),updated=time.time())
                    save('conversion-state.json',state)
            assert source_hash.hexdigest()==download['completed'][shard]['sha256'],'source changed after download'
        hashed.flush();os.fsync(hashed.fileno());size=hashed.tell();digest=hashed.digest.hexdigest();writer.close()
        used=sum(p.stat().st_size for d in [source,inputs] for p in d.iterdir() if p.is_file())
        assert used < 136*GIB,'local model preparation cap'
        part.rename(output)
        state.update(status='complete',ended=time.time(),gguf_bytes=size,gguf_sha256=digest,output=str(output))
        save('conversion-state.json',state)
    except BaseException as e:
        state.update(status='failed',error=repr(e),ended=time.time());save('conversion-state.json',state);raise


def gate():
    """Exhaustive finite BF16 values vs pinned quantizer; exact writer bytes."""
    single_cpu();guard()
    words=np.arange(65536,dtype=np.uint16);words=words[(words & 0x7f80)!=0x7f80]
    raw=words.astype('<u2').tobytes();floats=(words.astype('<u4')<<16).view('<f4')
    assert transform(raw,False)==gguf.quants.quantize(floats,gguf.GGMLQuantizationType.BF16).tobytes()
    assert transform(raw,True)==floats.tobytes()
    fixture=REPORT/'inputs'/('conversion-gate-'+str(time.time_ns()));fixture.mkdir(exist_ok=False)
    # Include negative, subnormal, zero and non-square matrix; deliberately split across rows.
    arr=(np.arange(15,dtype=np.float32)-7).reshape(3,5);encoded=gguf.quants.quantize(arr,gguf.GGMLQuantizationType.BF16)
    reference=fixture/'reference.gguf';actual=fixture/'bounded.gguf'
    w=gguf.GGUFWriter(reference,'qwen2');w.add_tensor('blk.0.attn_q.weight',encoded,raw_dtype=gguf.GGMLQuantizationType.BF16)
    w.write_header_to_file();w.write_kv_data_to_file();w.write_tensors_to_file();w.close()
    w=gguf.GGUFWriter(actual,'qwen2');w.add_tensor_info('blk.0.attn_q.weight',arr.shape,np.dtype('uint16'),len(encoded.tobytes()),raw_dtype=gguf.GGMLQuantizationType.BF16)
    w.write_header_to_file();w.write_kv_data_to_file();w.write_ti_data_to_file();stream=w.fout[0];w.write_padding(stream,stream.tell())
    b=encoded.tobytes()
    for i in range(0,len(b),8):stream.write(transform(b[i:i+8],False))
    w.write_padding(stream,len(b));w.close();assert actual.read_bytes()==reference.read_bytes()
    w=gguf.GGUFWriter(fixture/'metadata.gguf','qwen2');conf=json.loads((REPORT/'inputs/config.json').read_text())
    t=metadata(w,conf,REPORT/'inputs');w.write_header_to_file();w.write_kv_data_to_file();w.close()
    result=dict(status='passed',at=time.time(),finite_bf16_values_checked=len(words),byte_equal_gguf=True,tokenizer=t,resource=guard(),
                scope='bounded conversion primitive and pinned writer/tokenizer compatibility; actual 771 tensor conversion still pending')
    save('conversion-gate.json',result);print(json.dumps(result))


if __name__=='__main__':
    if sys.argv[1:]==['--gate']:gate()
    elif sys.argv[1:]==['--convert']:convert()
    else:raise SystemExit('use --gate or --convert')
