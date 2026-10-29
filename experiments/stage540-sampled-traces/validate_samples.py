"""Validate candidate CPU/PIM windows without claiming sampling representativeness.

All validation is local. The original large trace is not rehashed or copied.
The gzip archive is consumed to EOF to check its CRC and required footer.
"""
import argparse
from bisect import bisect_right
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import time

FIELDS = ('source_registers', 'destination_registers', 'address_source_registers')
U64 = (1 << 64) - 1


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def byte_range(va, size):
    require(type(va) is int and type(size) is int and 0 < size <= (1 << 20)
            and 0 <= va <= U64 - size + 1, 'invalid memory range')
    return va, size


def validate_pim(record, descriptor, names):
    require(record['operation'] == 'PIM_VMM_ACC'
            and record.get('config_source') == 'native_gpr_operands'
            and record.get('pim_capture') == 'native-instruction', 'PIM ABI mismatch')
    require(record.get('matrix_layout', 'column-major') == 'column-major', 'captured layout changed')
    slot = record['slot']
    require(type(slot) is int and 0 <= slot < descriptor['accumulator_pairs'], 'invalid accumulator slot')
    expected_pair = [names[f'zmm{2*slot}'], names[f'zmm{2*slot+1}']]
    require(record['source_registers'] == record['destination_registers'] == expected_pair,
            'PIM accumulator dependencies changed')
    require(record['address_source_registers'] == [names[n] for n in ('r8','r9','r10','rax','rcx')],
            'PIM address dependencies changed')
    vector_delta = record['vector_va'] - descriptor['vector_va']
    require(vector_delta >= 0 and vector_delta % 64 == 0, 'vector tile outside invocation')
    mb = vector_delta // 64
    matrix_delta = record['matrix_va'] - descriptor['matrix_va'] - mb * 64
    tile_stride = 64 * descriptor['ldm_elements']
    require(matrix_delta >= 0 and matrix_delta % tile_stride == 0, 'matrix tile outside invocation')
    kb = matrix_delta // tile_stride
    mt, kt = (descriptor['m'] + 31)//32, (descriptor['k'] + 31)//32
    pairs = descriptor['accumulator_pairs']
    group, expected_slot = divmod(kb, pairs)
    slots = min(pairs, kt - group*pairs)
    require(mb < mt and kb < kt and expected_slot == slot, 'tile or slot outside invocation')
    expected = dict(r8=record['matrix_va'], r9=record['vector_va'],
                    r10=descriptor['ldm_elements']*2,
                    rax=min(32, descriptor['m']-32*mb), rcx=min(32, descriptor['k']-32*kb))
    require(record['address_inputs'] == expected, 'captured GPR values disagree with descriptor')
    require(record['matrix_column_stride_bytes'] == expected['r10']
            and record['valid_m'] == expected['rax'] and record['valid_outputs'] == expected['rcx'],
            'PIM geometry changed')
    require('result_va' not in record, 'accumulator is a register, not a memory output')
    ranges = [byte_range(record['matrix_va'] + c*expected['r10'], 64)
              for c in range(expected['rcx'])] + [byte_range(record['vector_va'], 64)]
    return group*mt*pairs + mb*slots + slot, ranges


def validate(archive, state_path, markers_path, out):
    started = time.monotonic()
    state = json.loads(Path(state_path).read_text(encoding='utf-8'))
    require(state['status'] == 'extracted_pending_validation', 'source extraction incomplete')
    actual_sha = sha_file(archive)
    require(actual_sha == state['archive_sha256'], 'archive SHA mismatch')
    marker_bytes = Path(markers_path).read_bytes()
    markers = [json.loads(line) for line in marker_bytes.splitlines()]
    names = markers[0]['register_map']
    descriptors = {r['invocation_id']:r for r in markers if r['event']=='PIM_GEMV_BEGIN'}
    descriptor_ends = {r['invocation_id']:r['seq'] for r in markers if r['event']=='PIM_GEMV_END'}
    begins = sorted((d['seq'], i) for i,d in descriptors.items())
    # This metadata is used only for post-run validation, never for prediction.
    starts = [x[0] for x in begins]
    all_ids = set(names.values())
    rows = []
    footer = None
    current = None
    writers = {}
    prior_tile = {}
    source_cpu_index = None
    total = 0
    with gzip.open(archive, 'rt', encoding='utf-8') as stream:
        header = json.loads(next(stream))
        require(header['event'] == 'SAMPLE_ARCHIVE_HEADER', 'missing archive header')
        require(header['markers_sha256'] == hashlib.sha256(marker_bytes).hexdigest(), 'marker SHA mismatch')
        plan = header['plan']
        samples = {s['name']:s for s in plan['samples']}
        for line in stream:
            wrapper = json.loads(line)
            require(footer is None, 'record after archive footer')
            if wrapper['event'] == 'SAMPLE_ARCHIVE_FOOTER':
                footer = wrapper
                continue
            require(wrapper['event'] == 'SAMPLED_INSTRUCTION', 'unknown wrapper record')
            name, r = wrapper['sample'], wrapper['record']
            require(name in samples, 'unknown sample')
            s = samples[name]
            if current != name:
                require(name not in [row['name'] for row in rows], 'non-contiguous sample')
                require(name == plan['samples'][len(rows)]['name'], 'sample order changed')
                row = dict(name=name, counts={p:Counter() for p in ('warmup','measured','lookahead')},
                           first_seq=r['seq'], last_seq=None, dependency_liveins=Counter(),
                           measured_missing_producers=0, raw_capture_sha256=hashlib.sha256(),
                           selected_vpns=set(), measured_vpns=set(),
                           measured_invocations=set(), measured_pim_pcs=set())
                rows.append(row)
                current, writers, prior_tile, source_cpu_index = name, {}, {}, r['cpu_instruction_index']
                require(r['seq'] == s['warmup_begin'], 'wrong sample start')
            expected_seq = s['warmup_begin'] + sum(sum(c[k] for k in ('cpu','pim')) for c in row['counts'].values())
            require(r['seq'] == expected_seq, 'non-contiguous selected instructions')
            require(r['seq'] <= s['measured_end'], 'record beyond lookahead')
            require(r['cpu_instruction_index'] == source_cpu_index, 'CPU index discontinuity')
            phase = ('warmup' if r['seq'] < s['measured_begin'] else
                     'measured' if r['seq'] < s['measured_end'] else 'lookahead')
            for key in FIELDS:
                require(isinstance(r.get(key), list) and len(r[key]) == len(set(r[key]))
                        and all(type(x) is int and 0 < x <= 65535 for x in r[key]), 'invalid register operands')
                all_ids.update(r[key])
            reads = set(r['source_registers']) | set(r['address_source_registers'])
            liveins = reads - writers.keys()
            row['dependency_liveins'].update(str(x) for x in liveins)
            if phase == 'measured':
                row['measured_missing_producers'] += len(liveins)
            for reg in r['destination_registers']:
                writers[reg] = r['seq']
            require(type(r['pc']) is int and 0 <= r['pc'] <= U64, 'invalid PC')
            ranges = [(r['pc'],1)]
            if r['event'] == 'CPU_INSTR':
                require(isinstance(r.get('cpu_opcode'),str) and isinstance(r.get('memory_accesses'),list),
                        'missing exact-width CPU data')
                for access in r['memory_accesses']:
                    require(type(access['write']) is bool, 'ambiguous memory direction')
                    ranges.append(byte_range(access['va'],access['bytes']))
                source_cpu_index += 1
                row['counts'][phase]['cpu'] += 1
                row['counts'][phase]['branches'] += int(r.get('is_branch',False))
                row['counts'][phase]['memory_operands'] += len(r['memory_accesses'])
            else:
                require(r['event'] == 'PIM_OP', 'unknown source opcode')
                inv = r['invocation_id']
                require(inv in descriptors and descriptors[inv]['seq'] <= r['seq'] < descriptor_ends[inv],
                        'PIM outside source invocation')
                require(begins[bisect_right(starts,r['seq'])-1][1] == inv, 'wrong active invocation')
                tile, pim_ranges = validate_pim(r,descriptors[inv],names)
                if inv in prior_tile:
                    require(tile == prior_tile[inv] + 1, 'PIM tile sequence changed inside sample')
                prior_tile[inv] = tile
                ranges.extend(pim_ranges)
                row['counts'][phase]['pim'] += 1
                if phase == 'measured':
                    row['measured_invocations'].add(inv)
                    row['measured_pim_pcs'].add(r['pc'])
            for va,size in ranges:
                pages = range(va//4096,(va+size-1)//4096+1)
                row['selected_vpns'].update(pages)
                if phase == 'measured':
                    row['measured_vpns'].update(pages)
            row['last_seq'] = r['seq']
            row['raw_capture_sha256'].update(json.dumps(r,sort_keys=True,separators=(',',':')).encode()+b'\n')
            total += 1
            if total % 1000000 == 0:
                print(json.dumps(dict(validated_records=total,seconds=round(time.monotonic()-started,2))),flush=True)
    require(footer is not None and footer['status'] == 'candidate_samples_extracted', 'missing success footer')
    require(header['source_identity'] == footer['source_identity_after'], 'source changed during extraction')
    require(len(rows) == len(plan['samples']), 'missing selected window')
    for row,s,counts in zip(rows,plan['samples'],footer['counts']):
        for phase,expected in [('warmup',s['warmup_instructions']),('measured',s['measured_instructions']),('lookahead',1)]:
            require(row['counts'][phase]['cpu']+row['counts'][phase]['pim'] == expected, 'phase count mismatch')
        require(row['last_seq'] == s['measured_end'], 'wrong sample end')
        require(sum(c['cpu'] for c in row['counts'].values()) == counts['cpu']
                and sum(c['pim'] for c in row['counts'].values()) == counts['pim'], 'footer counter mismatch')
        row['raw_capture_sha256'] = row['raw_capture_sha256'].hexdigest()
        row['selected_page_count'] = len(row.pop('selected_vpns'))
        row['measured_page_count'] = len(row.pop('measured_vpns'))
        row['measured_invocations'] = sorted(row['measured_invocations'])
        row['measured_pim_pcs'] = sorted(row['measured_pim_pcs'])
    require(total == sum(c['records'] for c in footer['counts']), 'total footer mismatch')
    result = dict(schema='stage540-sample-validation-v1',status='extraction_validated_only',
                  model=state['model'],archive_sha256=actual_sha,archive_bytes=Path(archive).stat().st_size,
                  archive_crc_and_eof_checked=True,markers_sha256=header['markers_sha256'],
                  source_identity=header['source_identity'],source_path=header['source_path'],
                  source_register_ids=sorted(all_ids),plan=plan,samples=rows,total_records=total,
                  seconds=time.monotonic()-started,whole_model_performance_accepted=False,
                  warmup_convergence_validated=False,global_mapping_equivalence_validated=False,
                  livein_policy='Registers written before the retained prefix have no producer in the trace. '
                                'Read-only/live-in registers can remain so throughout; counters are diagnostics, '
                                'not proof of missing RAW dependencies. No numerical state is simulated.',
                  limits='Four diagnostic anchors, no statistical weights; no 32B/72B/405B real trace acquired.')
    out = Path(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x',encoding='utf-8') as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--archive',type=Path,required=True)
    p.add_argument('--state',type=Path,required=True)
    p.add_argument('--markers',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    r=validate(a.archive,a.state,a.markers,a.out)
    print(json.dumps({k:r[k] for k in ('status','model','total_records','seconds')}))


if __name__=='__main__':
    main()
