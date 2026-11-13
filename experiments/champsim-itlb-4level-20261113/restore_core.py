"""Restore the Stage 534 ChampSim C++ dependencies, excluding workloads and traces."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
import time


HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / "stage534-split-pim-v1-source"
OFFICIAL = "ChampSim/ChampSim/51588e1d6f97875fe8de1a3621d28668bff83fcf"
FORK = "fallsnow383hust-spec/ChampSim/37b76347b30ae78d014c25e7f56d2e8077574e7e"
FORK_FILES = {"inc/gemm_runtime_loop_context.h", "inc/gemm_translation_probe.h",
              "src/ooo_cpu.cc", "src/ptw.cc"}
OVERLAYS = {"inc/cache.h", "inc/channel.h", "src/cache.cc"}


def fetch(name):
    source = FORK if name in FORK_FILES else OFFICIAL
    url = f"https://raw.githubusercontent.com/{source}/{name}"
    for attempt in range(3):
        try:
            with urlopen(url, timeout=35) as response:
                return response.read()
        except HTTPError as error:
            if error.code < 500 and error.code != 429 or attempt == 2:
                raise
        except URLError:
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def restore(output):
    expected = json.loads((HERE / "core-sha256.json").read_text(encoding="utf-8"))
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(f"Choose a fresh output path: {output}")

    def populate(name):
        path = source_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name in OVERLAYS:
            data = (STAGE / "champsim_patch" / name).read_bytes().replace(b"\r\n", b"\n")
        else:
            data = fetch(name)
        path.write_bytes(data)

    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        source_dir = Path(temp) / "source"
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(populate, expected))
        patch = (STAGE / "native/champsim_stage3/core.patch").read_bytes().replace(b"\r\n", b"\n")
        # git apply ignores paths outside its current subdirectory when run inside
        # an enclosing project checkout. This temporary tree must be independent.
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(Path(temp)))
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "-"], cwd=source_dir,
                       input=patch, env=env, check=True)
        subprocess.run([sys.executable, str(STAGE / "scripts/apply_bounded_core.py"),
                        str(source_dir)], check=True)
        for name, expected_sha in expected.items():
            actual = hashlib.sha256((source_dir / name).read_bytes()).hexdigest()
            if actual != expected_sha:
                raise ValueError(f"Stage 534 source mismatch: {name}: {actual} != {expected_sha}")
        source_dir.rename(output)
    print(f"Verified {len(expected)} Stage 534 headers and sources in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    restore(parser.parse_args().output.resolve())
