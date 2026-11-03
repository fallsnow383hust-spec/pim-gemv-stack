"""Read one live RSS breakdown for a launched 32B CPU reference, without reading model data."""
import argparse
import json
import os
import re
import time
from pathlib import Path


ROOT = Path("/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1")
MODEL = ROOT / "Qwen2.5-32B-Instruct-bf16.gguf"
REFERENCE = ROOT / "reference-build/stage510-decode"
HEADER = re.compile(r"^[0-9a-f]+-[0-9a-f]+\s+\S+\s+[0-9a-f]+\s+([0-9a-f]+):([0-9a-f]+)\s+(\d+)(?:\s|$)")


def model_residency(lines, device, inode):
    """Sum RSS only for VMAs backed by the identified device and inode."""
    model_kib = total_kib = mappings = 0
    in_model = False
    for line in lines:
        header = HEADER.match(line)
        if header:
            major, minor, number = header.groups()
            in_model = (int(major, 16), int(minor, 16), int(number)) == (*device, inode)
            mappings += int(in_model)
        elif line.startswith("Rss:"):
            _, value, unit = line.split()
            if unit != "kB":
                raise ValueError("unrecognized smaps unit")
            total_kib += int(value)
            if in_model:
                model_kib += int(value)
    if not total_kib:
        raise ValueError("no readable resident memory data")
    return {"model_mappings": mappings, "model_rss_bytes": model_kib * 1024,
            "other_rss_bytes": (total_kib - model_kib) * 1024}


def check_identity(process, identity, expected_argv):
    fields = (process / "stat").read_text().rsplit(") ", 1)[1].split()
    argv = (process / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
    observed_command = b" ".join(argv).decode() + " "
    model_matches = argv.count(b"--model") == 1 and (b"--model", os.fsencode(MODEL)) in zip(argv, argv[1:])
    if (int(fields[19]) != identity["start_ticks"] or int(fields[2]) != identity["pgid"]
            or int(fields[3]) != identity["sid"] or observed_command != identity["command"]
            or argv != expected_argv or os.readlink(process / "exe") != str(REFERENCE) or not model_matches):
        raise RuntimeError("reference identity mismatch")


def sample(launch):
    receipt = json.loads(launch.read_text())
    identity = receipt["identity"]
    expected_argv = [os.fsencode(arg) for arg in receipt["argv"]]
    process = Path("/proc") / str(int(identity["pid"]))
    check_identity(process, identity, expected_argv)
    model_stat = MODEL.stat()
    device = (os.major(model_stat.st_dev), os.minor(model_stat.st_dev))
    fields = {"RssFile", "RssAnon", "RssShmem", "VmRSS", "VmSwap"}
    counts = {}
    for row in (process / "status").read_text().splitlines():
        key, _, value = row.partition(":")
        if key in fields:
            number, unit = value.split()
            if unit != "kB":
                raise ValueError("unrecognized status unit")
            counts[key] = int(number) * 1024
    if counts.keys() != fields:
        raise ValueError("incomplete status")
    with (process / "smaps").open() as stream:
        residency = model_residency(stream, device, model_stat.st_ino)
    check_identity(process, identity, expected_argv)
    return {"at": time.time(), "pid": identity["pid"], "start_ticks": identity["start_ticks"],
            "status_bytes": counts, **residency}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launch", type=Path, help="launch.json for the live reference process")
    print(json.dumps(sample(parser.parse_args().launch)))
