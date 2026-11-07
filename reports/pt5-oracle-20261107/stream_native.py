"""Bounded native-to-v12 transport; preserve original VAs and instruction order."""
import argparse
import functools
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

SEQ=re.compile(rb'"seq":([0-9]+)')
ESEQ=re.compile(rb'"event_seq":([0-9]+)')
REG=re.compile(rb'"(source_registers|destination_registers|address_source_registers)":(\[[0-9,]*\])')

def identity(path):
    s=Path(path).stat()
    return dict(bytes=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)

class Normalizer:
    def __init__(self,remap):
        self.remap={int(k):v for k,v in remap.items()}
        self.arrays=functools.lru_cache(maxsize=4096)(self._arrays)

    def _arrays(self,src,dst,addr):
        parse=lambda b:json.loads(b)
        a=parse(addr)
        source=[x for x in parse(src) if x not in a]
        return {b'source_registers':json.dumps([self.remap[x] for x in source],separators=(',',':')).encode(),
                b'destination_registers':json.dumps([self.remap[x] for x in parse(dst)],separators=(',',':')).encode(),
                b'address_source_registers':json.dumps([self.remap[x] for x in a],separators=(',',':')).encode()}

    def line(self,line,seq,begin):
        match=SEQ.search(line)
        if match is None or int(match[1])!=seq:raise ValueError('source instruction sequence mismatch')
        found=list(REG.finditer(line))
        if len(found)!=3:raise ValueError('missing or duplicate dependency fields')
        by_name={m[1]:m[2] for m in found}
        transformed=self.arrays(by_name[b'source_registers'],by_name[b'destination_registers'],by_name[b'address_source_registers'])
        output=REG.sub(lambda m:b'"'+m[1]+b'":'+transformed[m[1]],line)
        if not output.endswith(b'}\n') or b'"event_seq":' in output:
            raise ValueError('unsupported source framing')
        return output[:-2]+b',"event_seq":'+str(seq-begin).encode()+b',"rob_entries":1,"asid":1}\n'

def make_header(settings,job):
    begin,end,warm=job['begin'],job['end'],job['warmup_begin']
    return dict(event='TRACE_HEADER',schema='pim-mixed-trace-v12',cores=1,threads=1,asid=1,
        core_id=settings['plan']['core'],thread_id=settings['plan']['thread'],
        source_cpu_format='native-pim-jsonl-v1',pim_capture='native-instruction',
        measurement_begin_event_seq=begin-warm,host_instruction_limit=end-warm,
        decode_windows=[],register_full_to_dense=settings['remap'],
        policy_id='edge-plus-three-interior-strata-v1',sampling_unit={k:v for k,v in job.items() if k!='producer_result'},
        scope='full all-layer decode reference' if job['unit']=='full' else 'complete contiguous inter-layer interval; not isolated GEMV',
        source_path=settings['source'],global_page_inventory_sha256=settings['vm_sha256'])

def main():
    import resource
    ap=argparse.ArgumentParser();ap.add_argument('settings');ap.add_argument('job');ap.add_argument('--output');ap.add_argument('--cache-input')
    a=ap.parse_args();settings=json.loads(Path(a.settings).read_text());job=json.loads(Path(a.job).read_text())
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
    os.sched_setaffinity(0,{9})
    warm,end=job['warmup_begin'],job['end'];expected=settings['source_identity']
    assert identity(settings['source'])==expected
    out_path=Path(a.output) if a.output else None
    raw_out=out_path.open('xb') if out_path else sys.stdout.buffer
    out=gzip.GzipFile(fileobj=raw_out,mode='wb',compresslevel=1,mtime=0,filename='') if out_path else raw_out
    sha=hashlib.sha256();counts=dict(warm_cpu=0,warm_pim=0,measured_cpu=0,measured_pim=0,lookahead=0)
    started=time.monotonic();emitted=0;scanned=0;plain_bytes=0
    def emit(b):
        nonlocal plain_bytes
        sha.update(b);plain_bytes+=len(b);out.write(b)
    emit(json.dumps(make_header(settings,job),separators=(',',':')).encode()+b'\n')
    emit(json.dumps(settings['vm_map'],separators=(',',':')).encode()+b'\n')
    normal=Normalizer(settings['remap'])
    cache=bool(a.cache_input)
    source=Path(a.cache_input) if cache else Path(settings['source'])
    try:
        with gzip.open(source,'rb') as inp:
            if cache:
                cache_header=json.loads(next(inp));vm=json.loads(next(inp));assert vm==settings['vm_map']
                first=cache_header.get('sampling_unit',cache_header.get('sample_window'))['warmup_begin']
            else:first=0
            for seq,line in enumerate(inp,first):
                scanned=seq+1
                if seq%1000000==0:
                    if int(SEQ.search(line)[1])!=seq:raise ValueError('scan sequence checkpoint mismatch')
                    print(json.dumps(dict(scanned=scanned,emitted=emitted,seconds=round(time.monotonic()-started,2))),file=sys.stderr,flush=True)
                if seq<warm:continue
                if seq>end:break
                if cache:
                    assert int(SEQ.search(line)[1])==seq
                    b,n=ESEQ.subn(lambda m:b'"event_seq":'+str(seq-warm).encode(),line)
                    assert n==1
                else:b=normal.line(line,seq,warm)
                if seq==end:counts['lookahead']+=1
                else:
                    kind='pim' if b'"event":"PIM_OP"' in line else 'cpu'
                    if kind=='cpu' and b'"event":"CPU_INSTR"' not in line:raise ValueError('invalid instruction kind')
                    counts[('warm_' if seq<job['begin'] else 'measured_')+kind]+=1
                emit(b);emitted+=1
                if out_path and seq%100000==0 and out_path.stat().st_size>=384*1024**2:
                    raise RuntimeError('single RAM sample cache reached 384 MiB')
                if seq==end:break
        out.flush()
        if out_path:out.close();raw_out.close()
        expected_lookahead=0 if job.get('legacy_gate') else int(end<settings['plan']['source_total'])
        assert emitted==end-warm+expected_lookahead
        assert counts['lookahead']==expected_lookahead
        assert counts['measured_cpu']+counts['measured_pim']==end-job['begin']
        assert counts['measured_pim']==job['expected_pim']
        assert identity(settings['source'])==expected
        result=dict(status='passed',job=job,counts=counts,emitted=emitted,plain_bytes=plain_bytes,
                    normalized_plain_sha256=sha.hexdigest(),source_identity=expected,source_rehashed=False,
                    bytes=None if out_path is None else out_path.stat().st_size,
                    seconds=time.monotonic()-started,
                    compressed_sha256=None if out_path is None else file_sha(out_path))
        Path(job['producer_result']).write_text(json.dumps(result,separators=(',',':'))+'\n')
    finally:
        if out_path and not raw_out.closed:
            out.close();raw_out.close()

def file_sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

if __name__=='__main__':main()
