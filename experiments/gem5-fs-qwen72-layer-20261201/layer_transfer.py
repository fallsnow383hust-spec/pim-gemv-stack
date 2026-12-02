"""Reconstruct the exact verified layer payload near gem5 using untrusted ranged transport."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np

NAMES = {"attn_q":"self_attn.q_proj", "attn_k":"self_attn.k_proj", "attn_v":"self_attn.v_proj",
         "attn_output":"self_attn.o_proj", "ffn_gate":"mlp.gate_proj", "ffn_up":"mlp.up_proj",
         "ffn_down":"mlp.down_proj"}
CHUNK = 8 << 20
MIRROR = "https://modelscope.cn/models/Qwen/Qwen2.5-72B-Instruct/resolve/master/"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def bundle(assets, manifest_path, folder):
    info = json.loads((assets / "payload.json").read_text())
    assert sha(manifest_path) == info["manifest_sha256"]
    catalog = json.loads(manifest_path.read_bytes())
    folder.mkdir(parents=True, exist_ok=False)
    layout = []
    with (assets / "layer-payload.bin").open("rb") as payload:
        for name, red, cols in info["matrices"]:
            key = "model.layers.0." + NAMES[name] + ".weight"
            shard, = [s for s in catalog["shards"] if key in s["tensors"]]
            tensor = shard["tensors"][key]
            first, end = tensor["data_offsets"]
            assert tensor["shape"] == [cols, red] and end-first == red*cols*2
            digest = hashlib.sha256()
            for pos in range(0, end-first, CHUNK):
                data = payload.read(min(CHUNK, end-first-pos))
                assert len(data) == min(CHUNK, end-first-pos)
                digest.update(data)
            layout.append(dict(name=name, red=red, cols=cols, shard=shard["name"],
                               shard_size=shard["size"], start=shard["header_bytes"]+first,
                               length=end-first, packed_sha256=digest.hexdigest()))
        assert payload.tell() == info["real_weight_bytes"]
        with (folder / "tail.bin").open("xb") as dest:
            shutil.copyfileobj(payload, dest)
    for name in ("payload.json","layer_input.h"):
        shutil.copyfile(assets/name, folder/name)
    (folder / "regions.json").write_text(json.dumps(layout, indent=2))


def fetch(row, pos, directory):
    first = row["start"] + pos
    count = min(CHUNK, row["length"] - pos)
    span = f"{first}-{first+count-1}"
    cache = directory / str(pos)
    if cache.is_file() and cache.stat().st_size == count:
        return cache
    for attempt in range(6):
        try:
            req = Request(MIRROR + row["shard"] + f"?range={span}&attempt={attempt}",
                          headers={"Range":"bytes=" + span})
            with urlopen(req, timeout=50) as res, cache.open("wb") as out:
                assert res.status == 206 and res.headers["Content-Range"] == f"bytes {span}/{row['shard_size']}"
                shutil.copyfileobj(res, out, length=1 << 20)
            if cache.stat().st_size == count:
                return cache
            raise OSError("short response")
        except (OSError, AssertionError) as err:
            if attempt == 5:
                raise
            print("retry", row["name"], span, type(err).__name__, flush=True)
            time.sleep(min(2**attempt, 8))


def rebuild(folder, assets):
    info = json.loads((folder/"payload.json").read_text())
    assert sha(folder/"layer_input.h") == info["files"]["layer_input.h"]
    assert shutil.disk_usage(folder).free > (32 << 30) + 2*info["payload_bytes"]
    if (assets/"payload.json").is_file():
        assert sha(assets/"layer-payload.bin") == info["files"]["layer-payload.bin"]
        return
    target = folder/"layer-payload.bin"
    rows = json.loads((folder/"regions.json").read_text())
    with target.open("xb") as packed:
        for row in rows:
            directory = folder/row["name"]
            directory.mkdir(exist_ok=True)
            positions = range(0, row["length"], CHUNK)
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                pieces = list(pool.map(lambda pos: fetch(row, pos, directory), positions))
            rawpath = directory/"matrix.raw"
            with rawpath.open("wb") as raw:
                for piece in pieces:
                    with piece.open("rb") as stream:
                        shutil.copyfileobj(stream, raw)
            data = np.memmap(rawpath, dtype="<u2", mode="r", shape=(row["cols"], row["red"]))
            digest = hashlib.sha256()
            for ix in range(0, row["cols"], 32):
                tile = data[ix:ix+32].reshape(32, row["red"]//32, 32).transpose(2,1,0).tobytes()
                digest.update(tile)
                packed.write(tile)
            del data
            assert digest.hexdigest() == row["packed_sha256"], row["name"]
            print("verified matrix", row["name"], row["length"], flush=True)
            rawpath.unlink()
            for piece in pieces:
                piece.unlink()
        with (folder/"tail.bin").open("rb") as tail:
            shutil.copyfileobj(tail, packed)
    assert target.stat().st_size == info["payload_bytes"] and sha(target) == info["files"]["layer-payload.bin"]
    if not (assets/"payload.json").exists():
        direct = assets/"layer-payload.bin"
        if direct.exists():
            partial = assets/"layer-payload.direct-partial"
            assert not partial.exists()
            direct.rename(partial)
        os.link(target, direct)
        for name in ("layer_input.h", "payload.json"):
            temp = assets/(name+".ready")
            shutil.copyfile(folder/name, temp)
            temp.replace(assets/name)
    print("verified full payload", info["files"]["layer-payload.bin"], flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("bundle","rebuild"))
    ap.add_argument("folder", type=Path)
    ap.add_argument("assets", type=Path)
    ap.add_argument("--manifest", type=Path)
    args = ap.parse_args()
    if args.action == "bundle":
        bundle(args.assets, args.manifest, args.folder)
    else:
        rebuild(args.folder, args.assets)
