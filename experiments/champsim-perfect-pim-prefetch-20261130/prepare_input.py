"""Recover logical ChampSim replay records from the preserved 32B O3 archive."""

import argparse
import gzip
import hashlib
import json
import shutil
import struct
from pathlib import Path


RECORD = struct.Struct("<QQBBBBBQIQQQII")
HEADER = struct.Struct("<8sQQ")
PAGE = 4096
ARCHIVE_SHA = "d4a75c4fe412540346e272a825e76604045366cd7043e7315b949f7c22d7d414"
MAP_SHA = "cd33a4596bc906d3f7fa0f2395fa484df93b808741eb6d941e84fef8276a5e55"
RECEIPT_SHA = "8bd21ddcaee884289b5ffcc2cbf98bf6dfd4b74f499011a5e542644b1a4bbac4"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def encoded(item):
    return (json.dumps(item, separators=(",", ":")) + "\n").encode()


def header(warm, count, code_pages):
    return dict(event="TRACE_HEADER", schema="pim-mixed-trace-v12",
                measurement_begin_event_seq=warm, host_instruction_limit=count,
                decode_windows=[], instruction_pages=[[1, va] for va in sorted(code_pages)])


def mapping(segments):
    return dict(event="VM_PAGES", asid=1, segments=segments)


def touched_segments(full, touched):
    regions = sorted((s["va_base"], s["va_base"] + s["length"]) for s in full)
    selected = []
    cursor = 0
    for page in sorted(touched):
        while cursor < len(regions) and page >= regions[cursor][1]:
            cursor += 1
        assert cursor < len(regions) and regions[cursor][0] <= page, hex(page)
        if selected and selected[-1]["va_base"] + selected[-1]["length"] == page:
            selected[-1]["length"] += PAGE
        else:
            selected.append(dict(va_base=page, length=PAGE, page_size=PAGE))
    return selected


def pim(seq, pc, matrix, vector, stride, rows, cols, addresses, src, dst):
    return dict(event_seq=seq, pc=pc, event="PIM_OP", operation="PIM_VMM_ACC",
                matrix_va=matrix, vector_va=vector, matrix_column_stride_bytes=stride,
                valid_m=rows, valid_outputs=cols, source_registers=src,
                destination_registers=dst, address_source_registers=addresses)


def prepare_gate(out):
    with (out / "gate.jsonl.gz").open("xb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as stream:
            stream.write(encoded(header(32, 512, {0x400000})))
            stream.write(encoded(mapping([
                dict(va_base=0x400000, length=PAGE, page_size=PAGE),
                dict(va_base=0x10000000, length=1 << 26, page_size=PAGE),
                dict(va_base=0x20000000, length=PAGE, page_size=PAGE),
            ])))
            for seq in range(512):
                # Irregular base deltas and distinct pages per tile.
                base = 0x10000000 + ((seq * 13) % 97) * (1 << 19)
                acc = 64 + seq % 4 * 2
                stream.write(encoded(pim(seq, 0x400008, base, 0x20000000,
                    12288, 32, 32, [18, 19, 20, 21, 22], [acc, acc + 1], [acc, acc + 1])))


def prepare(archives, out):
    out.mkdir(exist_ok=False)
    prepare_gate(out)
    source = archives / "qwen32b-layer001-warm1.gz"
    source_map = archives / "qwen32b-sequential-global-v1.map"
    receipt_path = archives / "qwen32b-layer001-warm1.receipt.json"
    assert (sha(source), sha(source_map), sha(receipt_path)) == (
        ARCHIVE_SHA, MAP_SHA, RECEIPT_SHA,
    )
    receipt = json.loads(receipt_path.read_text())
    expected = receipt["counts"]
    segments = []
    for line in source_map.read_text().splitlines():
        va, _, size = map(lambda word: int(word, 16), line.split())
        assert va % PAGE == size % PAGE == 0 and size > 0
        segments.append(dict(va_base=va, length=size, page_size=PAGE))
    pages = set()
    data_pages = set()
    seen = dict(logical=0, uops=0, pim=0, measured_pim=0, cpu_memory_bytes=0)
    digest = hashlib.sha256()
    body = out / "logical-body.gz"
    with gzip.open(source, "rb") as src, body.open("xb") as raw:
        def read(count):
            data = src.read(count)
            assert len(data) == count
            digest.update(data)
            return data

        magic, warm, count = HEADER.unpack(read(HEADER.size))
        assert magic == b"PIMTRC01" and warm == receipt["effective_warm"]
        assert count == expected["logical"] == 27121567 and warm == 19027196
        with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1, mtime=0) as stream:
            buffer = bytearray()
            for seq in range(count):
                operands = []
                first = True
                while True:
                    (sequence, pc, kind, last, nsrc, ndst, naddress, va, size, matrix,
                     vector, stride, rows, cols) = RECORD.unpack(read(RECORD.size))
                    assert sequence == seq and naddress <= nsrc and kind <= 3
                    registers = struct.unpack("<" + "H" * (nsrc + ndst),
                                              read(2 * (nsrc + ndst)))
                    seen["uops"] += 1
                    if first:
                        sources = list(registers[naddress:nsrc])
                        address_regs = list(registers[:naddress])
                        expected_pc = pc
                        first = False
                    else:
                        assert registers[nsrc - 1] == 128 and pc == expected_pc
                    if size:
                        assert kind in (1, 2)
                        operands.append(dict(va=va, bytes=size, write=kind == 2))
                        seen["cpu_memory_bytes"] += size
                        data_pages.add(va & -PAGE)
                        data_pages.add((va + size - 1) & -PAGE)
                    if last:
                        destinations = list(registers[nsrc:])
                        break
                pages.add(pc & -PAGE)
                if kind == 3:
                    assert not operands and sources == destinations and len(sources) == 2
                    row = pim(seq, pc, matrix, vector, stride, rows, cols,
                              address_regs, sources, destinations)
                    seen["pim"] += 1
                    seen["measured_pim"] += seq >= warm
                    for j in range(cols):
                        address = matrix + j * stride
                        data_pages.add(address & -PAGE)
                        data_pages.add((address + 63) & -PAGE)
                    data_pages.add(vector & -PAGE)
                    data_pages.add((vector + 63) & -PAGE)
                else:
                    row = dict(event_seq=seq, pc=pc, event="CPU_INSTR",
                               cpu_opcode="UNRECORDED", source_registers=sources,
                               address_source_registers=address_regs,
                               destination_registers=destinations, memory_accesses=operands)
                buffer.extend(encoded(row))
                if len(buffer) >= 1024 * 1024:
                    stream.write(buffer)
                    buffer.clear()
                if seq and seq % 1000000 == 0:
                    print(f"decoded {seq:,}/{count:,} logical instructions", flush=True)
            if buffer:
                stream.write(buffer)
        seen["logical"] = count
        assert not src.read(1)
    assert digest.hexdigest() == receipt["stream_plain_sha256"]
    assert all(value == expected[key] for key, value in seen.items()), seen
    result = out / "qwen32-layer001-reconstructed.jsonl.gz"
    active_mapping = touched_segments(segments, pages | data_pages)
    with result.open("xb") as dest:
        with gzip.GzipFile(fileobj=dest, mode="wb", compresslevel=1, mtime=0) as metadata:
            metadata.write(encoded(header(warm, count, pages)))
            metadata.write(encoded(mapping(active_mapping)))
        with body.open("rb") as stream:
            shutil.copyfileobj(stream, dest)
    body.unlink()
    evidence = dict(source=source.name, source_sha256=ARCHIVE_SHA, map_sha256=MAP_SHA,
                    receipt_sha256=RECEIPT_SHA, sha256=sha(result), file=result.name,
                    counts=seen, warmup=warm, measured=count - warm,
                    instruction_pages=len(pages), mapped_pages=len(pages | data_pages),
                    original_mapped_pages=sum(s["length"] // PAGE for s in segments),
                    mapping_scope="recorded virtual pages touched in this input, reallocated by the common ChampSim layout",
                    scope="same logical window, recorded PCs, register sets, byte fragments and PIM addresses",
                    lost_metadata="CPU branch classification and original opcode labels absent in PIMTRC01")
    (out / "input.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.archives, args.output)
