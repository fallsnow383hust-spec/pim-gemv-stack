"""Read-only remote sampler of captured CPU/PIM instructions.

Writes a gzip stream to stdout; never writes the source host filesystem.
Samples are candidate trace inputs, not representative performance results.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import time


def make_plan(markers, layers, warmup=1000000, measured=250000):
    if warmup <= 0 or measured <= 0:
        raise ValueError('positive contiguous warmup and measured lengths required')
    meta, summary = markers[0], markers[-1]
    if meta.get('event') != 'TRACE_META' or summary.get('event') != 'TRACE_SUMMARY':
        raise ValueError('missing source framing')
    if meta.get('cpu_trace_format') != 'native-pim-jsonl-v1' or meta.get('memory_widths_exact') is not True:
        raise ValueError('source must retain exact-width native CPU/PIM records')
    if summary.get('collector_failed') or not summary.get('roi_closed') or summary.get('single_thread_violations') or summary.get('core_migrations'):
        raise ValueError('uncertified capture')
    boundaries = [r for r in markers if r['event'] == 'MEASURE_BEGIN']
    if len(boundaries) != 1:
        raise ValueError('ambiguous source ROI')
    start = boundaries[0]['seq']
    calls = [r for r in markers if r['event'] == 'PIM_GEMV_BEGIN' and r['seq'] >= start]
    if len(calls) != 7*layers+1:
        raise ValueError('expected complete dense model call inventory')
    choices = [('front_q',0), ('middle_q',7*(layers//2)), ('late_q',7*(layers-1)), ('lm_head',7*layers)]
    samples = []
    for name, index in choices:
        anchor = calls[index]
        begin, end = anchor['seq'], anchor['seq']+measured
        if begin < warmup or end >= summary['total_instructions']:
            raise ValueError('candidate extends beyond captured source')
        samples.append(dict(name=name, warmup_begin=begin-warmup, measured_begin=begin,
            measured_end=end, exclusive_trace_end=end+1,
            warmup_instructions=warmup, measured_instructions=measured,
            lookahead_instructions=1, anchor_invocation=anchor['invocation_id'],
            anchor_call_index=index, anchor_shape=[anchor['m'],anchor['k']],
            statistically_representative=False, weight=None))
    if any(a['exclusive_trace_end']>b['warmup_begin'] for a,b in zip(samples,samples[1:])):
        raise ValueError('initial extraction requires disjoint intervals')
    return dict(schema='stage540-native-sample-plan-v1', layers=layers,
        source_measured_begin=start, source_total_instructions=summary['total_instructions'],
        source_cpu_instructions=summary['cpu_instructions'], source_pim_instructions=summary['pim_instructions'],
        samples=samples, source_register_map=meta['register_map'],
        source_core=meta['core_id'], source_thread=meta['thread_id'],
        selection='predeclared front/middle/last Q and lm_head anchors, contiguous mixed instruction windows',
        state_policy='bounded preceding instruction history; global state equivalence and warmup convergence NOT validated',
        acceptance='trace extraction only; no whole-model CPI, speedup or prefetch claim',
        future_prefetch_comparison='same source intervals, VA/PA layout and ROI for none/Oracle/prefetch',
        source_numeric_scope='captured PIM substitution and CPU flow; not original x86 GEMV or independent numeric certification')


def identity(path):
    s=path.stat()
    return dict(bytes=s.st_size, mtime_ns=s.st_mtime_ns, inode=s.st_ino, device=s.st_dev)


def resources():
    result={}
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            result['MemAvailable']=int(line.split()[1])*1024
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(('VmRSS:', 'VmSwap:')):
            result[line.split(':')[0]]=int(line.split()[1])*1024
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--markers',type=Path,required=True)
    p.add_argument('--layers',type=int,required=True)
    p.add_argument('--warmup',type=int,default=1000000)
    p.add_argument('--measured',type=int,default=250000)
    p.add_argument('--cpu',type=int,required=True)
    p.add_argument('--seconds',type=int,default=1800)
    a=p.parse_args()
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    if a.cpu not in os.sched_getaffinity(0):
        raise ValueError('CPU outside allowed affinity')
    os.sched_setaffinity(0,{a.cpu})
    signal.alarm(a.seconds)
    marker_bytes=a.markers.read_bytes()
    markers=[json.loads(line) for line in marker_bytes.splitlines()]
    plan=make_plan(markers,a.layers,a.warmup,a.measured)
    before=identity(a.source)
    source_resources=resources()
    if source_resources['MemAvailable']<32*1024**3 or source_resources['VmSwap']:
        raise RuntimeError('read-only sampler admission: available-memory/swap boundary')
    started=time.monotonic()
    counts=[dict(records=0,cpu=0,pim=0,original_first=None,original_last=None) for _ in plan['samples']]
    active=0; records_read=0
    def emit(out, value):
        out.write(json.dumps(value,separators=(',',':')).encode()+b'\n')
    with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=1,mtime=0) as out:
        emit(out,dict(event='SAMPLE_ARCHIVE_HEADER',plan=plan,source_identity=before,
            source_path=str(a.source),markers_sha256=hashlib.sha256(marker_bytes).hexdigest(),
            resources=source_resources,server_files_created=0))
        with gzip.open(a.source,'rb') as stream:
            for seq,line in enumerate(stream):
                records_read=seq+1
                if not line.strip():
                    raise ValueError('blank source line changes instruction indexing')
                if seq % 1000000 == 0:
                    r=resources()
                    if r['MemAvailable']<32*1024**3 or r['VmSwap'] or r['VmRSS']>=256*1024**2:
                        raise RuntimeError('read-only sampler resource boundary')
                    sys.stderr.write(json.dumps(dict(scanned=seq,total=plan['source_total_instructions'],
                        elapsed_seconds=round(time.monotonic()-started,3),resources=r))+'\n')
                    sys.stderr.flush()
                    if json.loads(line)['seq'] != seq:
                        raise ValueError('source sequence checkpoint mismatch')
                if active < len(plan['samples']) and seq >= plan['samples'][active]['exclusive_trace_end']:
                    active+=1
                if active == len(plan['samples']):
                    break
                sample=plan['samples'][active]
                if seq < sample['warmup_begin']:
                    continue
                record=json.loads(line)
                if record['seq']!=seq or record['event'] not in ('CPU_INSTR','PIM_OP'):
                    raise ValueError('invalid selected instruction')
                for k in ('source_registers','destination_registers','address_source_registers'):
                    if not isinstance(record.get(k),list):
                        raise ValueError('missing captured dependencies')
                if record['event']=='CPU_INSTR' and not isinstance(record.get('memory_accesses'),list):
                    raise ValueError('missing exact-width memory operands')
                c=counts[active];c['records']+=1;c['cpu' if record['event']=='CPU_INSTR' else 'pim']+=1
                if c['original_first'] is None:c['original_first']=seq
                c['original_last']=seq
                emit(out,dict(event='SAMPLED_INSTRUCTION',sample=sample['name'],record=record))
        for s,c in zip(plan['samples'],counts):
            if c['records']!=s['warmup_instructions']+s['measured_instructions']+1:
                raise ValueError('source ended before a complete sample')
            if (c['original_first'],c['original_last'])!=(s['warmup_begin'],s['measured_end']):
                raise ValueError('sample endpoints changed')
        if identity(a.source)!=before:
            raise ValueError('source file changed during extraction')
        emit(out,dict(event='SAMPLE_ARCHIVE_FOOTER',status='candidate_samples_extracted',counts=counts,
            source_identity_after=identity(a.source),source_prefix_records_read=records_read,
            entire_source_rehashed=False,source_gzip_full_crc_checked=False,
            selection_does_not_validate_history=True,seconds=time.monotonic()-started,resources=resources()))


if __name__=='__main__':
    main()
