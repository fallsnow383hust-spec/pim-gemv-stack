"""Generate bounded future-PIM hints and a cross-PC functional gate."""

import argparse
import gzip
import json
from pathlib import Path

from prepare_input import PAGE, encoded, header, mapping, pim, sha


def sidecar(source, output, expected_sha, expected_count):
    assert sha(source) == expected_sha
    count = 0
    with gzip.open(source, "rb") as stream, output.open("x", encoding="ascii") as hints:
        for line in stream:
            if b'"event":"PIM_OP"' not in line:
                continue
            r = json.loads(line)
            hints.write("{} {} {} {} {} {} {} {}\n".format(
                r["event_seq"] + 1, r["pc"], r.get("asid", 1), r["matrix_va"],
                r["vector_va"], r["matrix_column_stride_bytes"], r["valid_m"], r["valid_outputs"]))
            count += 1
    assert count == expected_count, count
    return {"file": output.name, "sha256": sha(output), "pim_count": count, "source_sha256": expected_sha}


def prepare_overlap_gate(out):
    """Each even tile shares one page with the following odd tile."""
    out.mkdir(exist_ok=False)
    gate = out / "gate.jsonl.gz"
    warm, count = 16, 128
    with gate.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as stream:
        stream.write(encoded(header(warm, count, {0x400000})))
        stream.write(encoded(mapping([
            dict(va_base=0x400000, length=PAGE, page_size=PAGE),
            dict(va_base=0x10000000, length=(count // 2) * 0x10000, page_size=PAGE),
            dict(va_base=0x50000000, length=PAGE, page_size=PAGE),
        ])))
        for seq in range(count):
            pair, member = divmod(seq, 2)
            base = 0x10000000 + pair * 0x10000 + member * (PAGE - 64)
            acc = 64 + member * 2
            stream.write(encoded(pim(seq, 0x400008 + member * 8, base, 0x50000000,
                64, 32, 32, [18, 19, 20, 21, 22], [acc, acc + 1], [acc, acc + 1])))
    info = sidecar(gate, out / "gate.hints", sha(gate), count)
    info.update(warmup=warm, measured=count - warm, measured_pim=count - warm)
    (out / "manifest.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=Path("inputs"))
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False)
    gate = args.out / "gate.jsonl.gz"
    warm, count = 128, 1024
    with gate.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as stream:
        stream.write(encoded(header(warm, count, {0x400000})))
        stream.write(encoded(mapping([
            dict(va_base=0x400000, length=PAGE, page_size=PAGE),
            dict(va_base=0x10000000, length=1 << 26, page_size=PAGE),
            dict(va_base=0x50000000, length=4 * PAGE, page_size=PAGE),
        ])))
        for seq in range(count):
            row, slot = divmod(seq, 4)
            stride = 12288
            base = 0x10000000 + ((row * 13) % 31) * (1 << 21) + slot * 32 * stride + (row % 16) * 64
            acc = 64 + slot * 2
            stream.write(encoded(pim(seq, 0x400008 + slot * 8, base, 0x50000000 + row * 64,
                stride, 32, 32, [18, 19, 20, 21, 22], [acc, acc + 1], [acc, acc + 1])))
    gate_info = sidecar(gate, args.out / "gate.hints", sha(gate), count)
    gate_info.update(warmup=warm, measured=count - warm, measured_pim=count - warm)
    full_info = sidecar(args.source, args.out / "full.hints",
        "28923bfd279ca45d017c3b7dc0d13c54cb07144c6d638323bb5123e3ddfb40bc", 1_712_640)
    (args.out / "manifest.json").write_text(json.dumps({"gate": gate_info, "full": full_info}, indent=2) + "\n")


if __name__ == "__main__":
    main()
