"""Turn validated candidate windows into existing mixed-v12 replay inputs.

No PIM lowering, address synthesis, or model-weight remapping is performed.
The frozen replay binary can consume these inputs without a simulator patch.
"""
import argparse
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path

from validate_samples import require,sha_file,FIELDS


def register_mapping(ids,names):
    remap={names[n]:v for n,v in (('rsp',6),('rflags',25),('rip',26))}
    require(len(remap)==3,'special registers alias')
    available=iter(x for x in range(1,256) if x not in (6,25,26))
    for reg in sorted(ids):
        if reg not in remap:
            remap[reg]=next(available)
    return remap


def normalize_record(original,remap,begin,core,thread):
    record=deepcopy(original)
    for key in FIELDS:
        record[key]=[remap[r] for r in original[key]]
    # Exactly the same dependency-set convention as frozen native_pim_trace.py.
    record['source_registers']=[r for r in record['source_registers']
                                if r not in record['address_source_registers']]
    inverse={v:k for k,v in remap.items()}
    require(len(inverse)==len(remap),'register mapping is not injective')
    for key in ('destination_registers','address_source_registers'):
        require([inverse[x] for x in record[key]]==original[key],'register information lost')
    require({inverse[x] for x in record['source_registers']+record['address_source_registers']}
            ==set(original['source_registers']+original['address_source_registers']),
            'source dependency set changed')
    record.update(event_seq=original['seq']-begin,rob_entries=1,asid=1,
                  core_id=core,thread_id=thread,
                  origin='native capture sampled contiguously; original seq/PC/VAs retained')
    return record


def normalize(archive,validation_path,metadata_path,out):
    validation=json.loads(validation_path.read_text(encoding='utf-8-sig'))
    require(validation['status']=='extraction_validated_only','unvalidated archive')
    require(sha_file(archive)==validation['archive_sha256'],'archive changed since validation')
    metadata=json.loads(metadata_path.read_text(encoding='utf-8-sig'))
    if 'header' in metadata:
        remap={int(k):v for k,v in metadata['header']['register_full_to_dense'].items()}
        map_policy='original full-source VM_MAP and original dense register map'
    else:
        require(metadata['status']=='full_capture_inventory_passed','global inventory incomplete')
        require(metadata['source_identity']==validation['source_identity'],'different source capture')
        require(metadata['markers_sha256']==validation['markers_sha256'],'different source markers')
        remap=register_mapping(validation['source_register_ids'],validation['plan']['source_register_map'])
        map_policy='full-capture CPU/PC plus all model invocation ranges; one fixed global register map'
    require(set(validation['source_register_ids'])<=remap.keys(),'unmapped architectural register')
    vm=metadata['vm_map']
    require(vm['event'] in ('VM_MAP','VM_PAGES'),'invalid global virtual inventory')
    out.mkdir(parents=True,exist_ok=False)
    samples={s['name']:s for s in validation['plan']['samples']}
    results=[];current=None;target=None;last=None
    count=0
    def emit(record):
        target.write(json.dumps(record,separators=(',',':'))+'\n')
    try:
        with gzip.open(archive,'rt',encoding='utf-8') as stream:
            source_header=json.loads(next(stream))
            for line in stream:
                wrapper=json.loads(line)
                if wrapper['event']=='SAMPLE_ARCHIVE_FOOTER':break
                name=wrapper['sample'];r=wrapper['record'];s=samples[name]
                if name!=current:
                    require(target is None,'previous sample did not close')
                    current=name;count=0
                    path=out/(name+'.jsonl.gz')
                    target=gzip.open(path,'xt',encoding='utf-8',compresslevel=1)
                    header=dict(event='TRACE_HEADER',schema='pim-mixed-trace-v12',cores=1,threads=1,
                                asid=1,core_id=validation['plan']['source_core'],thread_id=validation['plan']['source_thread'],
                                source_cpu_format='native-pim-jsonl-v1',pim_capture='native-instruction',
                                scope='contiguous diagnostic mixed CPU/PIM sample, not a full decode token',
                                measurement_begin_event_seq=s['warmup_instructions'],decode_windows=[],
                                register_full_to_dense={str(k):v for k,v in remap.items()},
                                sample_window=s,source_archive_sha256=validation['archive_sha256'],
                                global_metadata_sha256=sha_file(metadata_path),global_mapping_policy=map_policy,
                                measurement_policy='drain warmup in-flight work; retain TLB/PWC/cache/predictor; drain at sample EOF',
                                sampling_weights=None,warmup_convergence_validated=False,
                                numeric_inference_certification=False)
                    emit(header);emit(vm)
                if r['seq']==s['measured_end']:
                    # The frozen reader uses next PC only for a taken branch.
                    # Reject, rather than silently corrupt, an unsupported end.
                    require(last is not None and not(last.get('is_branch') and last.get('branch_taken')),
                            'taken branch at sample end needs an explicit bounded-reader patch')
                    require(count==s['warmup_instructions']+s['measured_instructions'],'wrong replay count')
                    target.close();target=None
                    results.append(dict(name=name,trace=path.name,bytes=path.stat().st_size,sha256=sha_file(path),
                                        total_instructions=count,warmup=s['warmup_instructions'],measured=s['measured_instructions'],
                                        last_measured_pc=last['pc'],last_measured_event=last['event'],
                                        last_measured_opcode=last.get('cpu_opcode'),
                                        captured_lookahead_pc=r['pc'],lookahead_not_retired=True,
                                        branch_lookahead_preserved='All internal records retain successor PC; final measured instruction is not a taken branch.'))
                    print(json.dumps(results[-1]),flush=True)
                    continue
                normalized=normalize_record(r,remap,s['warmup_begin'],
                                            validation['plan']['source_core'],validation['plan']['source_thread'])
                require(normalized['event_seq']==count,'replay sequence discontinuity')
                emit(normalized);last=r;count+=1
    finally:
        if target is not None:target.close()
    require(len(results)==len(samples),'missing normalized sample')
    manifest=dict(schema='stage540-normalized-samples-v1',status='replay_inputs_prepared',
                  model=validation['model'],archive_sha256=validation['archive_sha256'],
                  global_metadata_sha256=sha_file(metadata_path),mapping_policy=map_policy,
                  global_page_count=sum(s['length']//s['page_size'] for s in vm['segments']),
                  samples=results,simulator_modified=False,whole_model_performance_accepted=False)
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    return manifest


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--archive',type=Path,required=True)
    p.add_argument('--validation',type=Path,required=True)
    p.add_argument('--global-metadata',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    normalize(a.archive,a.validation,a.global_metadata,a.out)


if __name__=='__main__':main()
