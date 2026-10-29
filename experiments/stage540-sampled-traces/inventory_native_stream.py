"""Read-only whole-capture VA inventory; emit compact intervals, not a trace.

PIM weight/activation ranges come from every captured invocation. CPU exact
byte operands and PCs are scanned across the entire original stream. This is
an input preparation pass, not a functional TLB run or a performance model.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import signal
import sys
import time


def stat_identity(path):
    s=path.stat()
    return dict(bytes=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)


def resources():
    result={}
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):result['MemAvailable']=int(line.split()[1])*1024
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(('VmRSS:','VmSwap:')):result[line.split(':')[0]]=int(line.split()[1])*1024
    return result


def merge_intervals(intervals):
    merged=[]
    for start,end in sorted(intervals):
        if merged and start<=merged[-1][1]:
            merged[-1][1]=max(end,merged[-1][1])
        else:merged.append([start,end])
    return merged


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--markers',type=Path,required=True)
    p.add_argument('--cpu',type=int,required=True)
    a=p.parse_args()
    resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.sched_setaffinity(0,{a.cpu});signal.alarm(1800)
    marker_bytes=a.markers.read_bytes()
    markers=[json.loads(line) for line in marker_bytes.splitlines()]
    meta,summary=markers[0],markers[-1]
    assert meta['memory_widths_exact'] and summary['event']=='TRACE_SUMMARY'
    assert summary['roi_closed'] and not summary.get('collector_failed')
    original=stat_identity(a.source)
    intervals=[]
    def add_range(va,size):
        assert type(va) is int and type(size) is int and size>0 and 0<=va<=2**64-size
        intervals.append([va//4096,(va+size-1)//4096+1])
    calls=[m for m in markers if m['event']=='PIM_GEMV_BEGIN']
    for m in calls:
        padded=((m['m']+31)//32)*64
        assert m['ldm_elements']*2>=padded
        add_range(m['matrix_va'],(m['k']-1)*m['ldm_elements']*2+padded)
        add_range(m['vector_va'],padded)
        add_range(m['result_va'],m['k']*4)
    pim_intervals=merge_intervals(intervals)
    cpu_pages=set();pc_pages=set();cpu=pim=operands=0
    pc_pattern=re.compile(rb'"pc":([0-9]+)')
    started=time.monotonic();peak=0
    with gzip.open(a.source,'rb') as stream:
        for n,line in enumerate(stream):
            if n%1000000==0:
                r=resources();peak=max(peak,r['VmRSS'])
                assert r['MemAvailable']>=32*1024**3 and r['VmSwap']==0 and r['VmRSS']<512*1024**2
                assert json.loads(line)['seq']==n
                print(json.dumps(dict(records=n,seconds=round(time.monotonic()-started,2),resources=r)),file=sys.stderr,flush=True)
            match=pc_pattern.search(line)
            assert match is not None
            pc_pages.add(int(match[1])//4096)
            if b'"event":"PIM_OP"' in line:
                pim+=1
            else:
                assert b'"event":"CPU_INSTR"' in line
                cpu+=1
                if b'"memory_accesses":[]' not in line:
                    record=json.loads(line)
                    for mem in record['memory_accesses']:
                        va,size=mem['va'],mem['bytes']
                        assert type(mem['write']) is bool and 0<size<=1024**2 and 0<=va<=2**64-size
                        cpu_pages.update(range(va//4096,(va+size-1)//4096+1));operands+=1
    assert cpu==summary['cpu_instructions'] and pim==summary['pim_instructions']
    assert cpu+pim==summary['total_instructions']
    assert stat_identity(a.source)==original
    merged=merge_intervals(pim_intervals+[[v,v+1] for v in cpu_pages|pc_pages])
    result=dict(schema='stage540-global-va-inventory-v1',status='full_capture_inventory_passed',
                source_path=str(a.source),source_identity=original,
                markers_sha256=hashlib.sha256(marker_bytes).hexdigest(),
                source_crc_and_eof_checked=True,source_rehashed=False,server_files_created=0,
                total_instructions=cpu+pim,cpu_instructions=cpu,pim_instructions=pim,
                cpu_memory_operands=operands,cpu_page_count=len(cpu_pages),pc_page_count=len(pc_pages),
                invocation_count=len(calls),page_count=sum(e-b for b,e in merged),
                vm_map=dict(event='VM_PAGES',asid=1,segments=[dict(va_base=b*4096,length=(e-b)*4096,page_size=4096) for b,e in merged]),
                policy='Full-model invocation ranges plus all captured CPU byte operands and PCs; no per-window physical remapping.',
                seconds=time.monotonic()-started,peak_sampled_rss_bytes=peak,resources=resources())
    print(json.dumps(result,separators=(',',':')))


if __name__=='__main__':main()
