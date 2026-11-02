"""Cut bounded, contiguous windows from accepted layer-5 archives."""
import gzip
import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ORIG = REPO / 'reports/stage541-layer-sampling'
REPORT = REPO / 'reports/qwen-layer5-prefetch'
WORK = REPORT / 'raw' / 'setup'
WARM, COUNT = 32768, 65536
EVENT_SEQ = re.compile(rb'"event_seq":(\d+)')


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def extract(model):
    archive=ORIG/'traces'/f'{model}-layer-005.jsonl.gz'
    receipt=read(archive.with_name(f'{model}-layer-005.receipt.json'))
    assert archive.stat().st_size==receipt['bytes']
    manifest={}
    with gzip.open(archive,'rb') as inp:
        header=json.loads(inp.readline()); vm=inp.readline(); job=header['sampling_unit']
        assert job['warmup_layers']==1 and job['unit']=='layer-005'
        base=header['measurement_begin_event_seq']; n=job['end']-job['begin']; cursor=0
        offsets=[('q7_early',65536),('q7_mid',n//2)] if model=='qwen7b' else [('s17_early',65536),('s17_mid',n//2)]
        for name,offset in offsets:
            start=base+offset-WARM; length=WARM+COUNT
            while cursor<start:
                if not inp.readline(): raise ValueError('unexpected end of archive')
                cursor+=1
            h=dict(header,measurement_begin_event_seq=WARM,host_instruction_limit=length,scope='bounded layer-5 diagnostic')
            h['sampling_unit']=dict(unit=name,warmup_begin=job['warmup_begin']+start,begin=job['begin']+offset,end=job['begin']+offset+COUNT)
            out=WORK/(name+'.jsonl.gz'); pim=0
            partial=out.with_suffix('.partial')
            with partial.open('wb') as raw, gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,compresslevel=1,filename='') as gz:
                gz.write(json.dumps(h,separators=(',',':')).encode()+b'\n'); gz.write(vm)
                for seq in range(length+1):
                    line=inp.readline(); tok=EVENT_SEQ.search(line)
                    assert tok and int(tok[1])==cursor and f'"seq":{job["warmup_begin"]+cursor},'.encode() in line
                    if WARM<=seq<length: pim+=b'"event":"PIM_OP"' in line
                    gz.write(line[:tok.start(1)]+str(seq).encode()+line[tok.end(1):]);cursor+=1
            if out.exists(): assert sha(out)==sha(partial)
            partial.replace(out)
            manifest[name]=dict(model=model,file=out.name,bytes=out.stat().st_size,sha256=sha(out),expected_pim=pim,
                                warmup=WARM,count=COUNT,source_sha256_receipt=receipt['sha256'],source_measurement_offset=offset)
    return manifest


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    cases={}
    controls={}
    for model in ('qwen7b','smollm17'):
        cases.update(extract(model))
        base=ORIG/f'evidence/runs/{model}-layer-005-w1-baseline'
        config=base/'config.json'; (WORK/f'{model}-config.json').write_bytes(config.read_bytes())
        stats=read(base/'output.json')['summary']; controls[model]=dict(layout=stats['physical_layout']['layout_sha256'],
              pages=stats['physical_layout']['data_pages'],config_sha256=sha(config))
    q=ORIG/'evidence/runs/qwen7b-layer-005-w1-baseline'; job=read(q/'job.json')
    rec=read(ORIG/'traces/qwen7b-layer-005.receipt.json')
    cases['q7_full']=dict(model='qwen7b',file='qwen7b-layer-005.jsonl.gz',bytes=rec['bytes'],source_sha256_receipt=rec['sha256'],
                           warmup=job['begin']-job['warmup_begin'],count=job['end']-job['begin'],expected_pim=job['expected_pim'])
    prior=REPO/'reports/qwen7b-mshr-layer5/raw'; controls['full_off']={}
    for slots,path in [(4,q),(16,prior/'frozen-16'),(1088,prior/'observer-1088')]:
        s=read(path/'output.json')['summary'];controls['full_off'][str(slots)]=dict(cycles=s['measurement']['cycles'],whole=s['cycles'],measurement_sha256=digest(s['measurement']))
    (WORK/'manifest.json').write_text(json.dumps(dict(cases=cases,controls=controls),indent=2)+'\n')


if __name__=='__main__': main()
