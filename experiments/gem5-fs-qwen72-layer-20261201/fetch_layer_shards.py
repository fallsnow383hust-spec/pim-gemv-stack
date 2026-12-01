"""Retrieve and verify the two pinned official shards containing the complete first layer."""
import argparse
import concurrent.futures
import hashlib
import json
import shutil
import time
from pathlib import Path
from urllib.request import Request, urlopen

REV = "495f39366efef23836d0cfae4fbe635880d2be31"
MANIFEST = "6a7b6deaa09e899743f250aa1e03e417945965dea677ea14ed311a5986efa9c5"
CHUNK = 16 << 20


def download(cache, entry, offset):
    length = min(CHUNK, entry["size"] - offset)
    part = cache / f"{entry['name']}.{offset}.chunk"
    if part.is_file() and part.stat().st_size == length:
        return part
    end = offset + length - 1
    span = f"{offset}-{end}"
    url = f"https://huggingface.co/Qwen/Qwen2.5-72B-Instruct/resolve/{REV}/{entry['name']}"
    temp = part.with_suffix(".partial")
    for attempt in range(6):
        try:
            req = Request(f"{url}?range={span}&try={attempt}",
                          headers={"Range": "bytes=" + span})
            with urlopen(req, timeout=55) as response, temp.open("wb") as out:
                if response.status != 206 or response.headers.get("Content-Range") != f"bytes {span}/{entry['size']}":
                    raise ValueError("wrong range " + span)
                shutil.copyfileobj(response, out, length=1 << 20)
            if temp.stat().st_size != length:
                raise OSError("short response for " + span)
            temp.replace(part)
            return part
        except (OSError, ValueError) as exc:
            if attempt == 5:
                raise
            print(f"retry {entry['name']} {span} {type(exc).__name__}", flush=True)
            time.sleep(min(2 ** attempt, 10))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("cache", type=Path)
    args = p.parse_args()
    raw = args.manifest.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == MANIFEST
    entries = json.loads(raw)["shards"][:2]
    args.cache.mkdir(exist_ok=True, parents=True)
    assert shutil.disk_usage(args.cache).free > (32 << 30) + sum(s["size"] for s in entries) * 2
    for entry in entries:
        final = args.cache / entry["name"]
        if final.exists():
            with final.open("rb") as stream:
                assert hashlib.file_digest(stream, "sha256").hexdigest() == entry["sha256"]
            continue
        offsets = range(0, entry["size"], CHUNK)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(download, args.cache, entry, i) for i in offsets]
            for count, job in enumerate(concurrent.futures.as_completed(futures), 1):
                job.result()
                if count % 16 == 0:
                    print(f"{entry['name']} {count}/{len(futures)} chunks", flush=True)
        digest = hashlib.sha256()
        staging = final.with_suffix(".assembling")
        with staging.open("wb") as out:
            for job in futures:
                with job.result().open("rb") as stream:
                    for data in iter(lambda: stream.read(2 << 20), b""):
                        digest.update(data)
                        out.write(data)
        assert staging.stat().st_size == entry["size"] and digest.hexdigest() == entry["sha256"]
        staging.replace(final)
        for job in futures:
            job.result().unlink()
        print(f"verified {entry['name']} {digest.hexdigest()}", flush=True)


if __name__ == "__main__":
    main()
