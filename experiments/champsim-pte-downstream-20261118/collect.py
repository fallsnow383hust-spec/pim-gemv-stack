"""Archive only bounded, verified experiment evidence and pair exclusively against the new baselines."""
import argparse
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from profiles import CASES, ROOT, WEIGHTS, WINDOWS, check, read, verify_summary

REPO = ROOT.parents[1]
REPORT = REPO / "reports/champsim-pte-downstream-20261118"
CONTROLS = REPO / "experiments/champsim-ptw-capacity-20261117/controls32.json"
REMOTE = """
import base64, gzip, json, pathlib, sys
root=pathlib.Path('/tmp/pim-pte-downstream-32b-20261118')
def load(path):
    return json.loads(path.read_bytes())
payload={'build':load(root/'build.json') if (root/'build.json').exists() else None,
         'lanes':{},'failures':{},'rows':{},'raw':{},'configs':{}}
launch=root/'launch.json'
payload['launch']=load(launch) if launch.exists() else None
local=set(sys.argv[1:])
for p in (root/'lanes').glob('*.json'):
    lane=load(p)
    if lane.get('status')=='running':
        log=root/lane['attempt']/'sim.log'
        if log.is_file():
            with log.open('rb') as f:
                f.seek(max(0,log.stat().st_size-16384))
                for line in f:
                    if line.startswith(b'STAGE511_PROGRESS '):
                        try: lane['progress']=json.loads(line.split(b' ',1)[1])
                        except ValueError: pass
    payload['lanes'][p.stem]=lane
for p in (root/'failures').glob('*.json'):
    payload['failures'][p.stem]=load(p)
for p in (root/'results').glob('*.json'):
    row=load(p)
    payload['rows'][p.stem]=row
    if p.stem in local: continue
    path=(root/row['attempt']/'output.json').resolve()
    assert path.is_relative_to(root/'attempts') and path.stat().st_size<8*1024*1024
    payload['raw'][p.stem]=base64.b64encode(gzip.compress(path.read_bytes(),mtime=0)).decode()
for p in root.glob('*-slots-0.cfg'):
    payload['configs'][p.name]=p.read_text()
print(json.dumps(payload,separators=(',',':')))
"""


def publish(path, data):
    if path.exists() and path.read_bytes() == data:
        return
    temp = path.with_name(path.name + "." + str(os.getpid()) + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def document(path, value):
    publish(path, (json.dumps(value, indent=2, sort_keys=True)+"\n").encode())


def weighted_report(totals):
    labels = {"baseline":"8/16 基线", "mshr-only":"仅放宽两级数据 MSHR",
              "leaf-release":"仅释放末级等待", "mshr-release":"MSHR 扩容＋末级释放",
              "pim-l1":"仅 PIM 数据 L1 TLB 命中", "walkers":"组合 Oracle 再扩 walker",
              "walkers-queue":"组合 Oracle 再扩 walker 和 pending"}
    lines = ["# Qwen2.5-32B 七窗重新配对的正式结果", "",
             "49/49 次正式仿真通过。七窗统一使用去掉独立 PTE 行门限的新设置。"
             "每项以新 8/16 基线的加权周期除以相应配置的加权周期。", "",
             "| 配置 | 加权周期 | 相对新基线 |", "| --- | ---: | ---: |"]
    for case, label in labels.items():
        lines.append(f'| {label} | {totals[case]:,} | {totals["baseline"]/totals[case]:.6f}× |')
    lines.extend(["", "在已经放宽两级数据 MSHR 时，单独加入末级释放的配对加速比"
                  f'为 {totals["mshr-only"]/totals["mshr-release"]:.6f}×。'
                  "这两个配置都保留四个 walker、四项 pending 以及计时的缓存与 DRAM。",
                  "", "[逐窗原始统计和测量区间](formal.json) · [原始压缩输出](raw)"])
    publish(REPORT/"RESULTS.md", ("\n".join(lines)+"\n").encode("utf-8"))


def update(identity):
    raw = REPORT / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    local = [p.name.removesuffix(".json.gz") for p in raw.glob("*.json.gz")]
    keys = {w+"--"+c for w in WINDOWS for c in CASES}
    check(set(local) <= keys, "unknown local raw output")
    args = ["ssh","-T","-i",str(identity),"-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
            "-o","ConnectTimeout=12","pim-server","python3","-B","-",*local]
    remote = json.loads(subprocess.check_output(args, input=REMOTE.encode(), timeout=90))
    rows, build = remote["rows"], remote["build"]
    check(set(rows) <= keys, "unknown remote case")
    if build:
        check(build["status"] == "passed" and set(build["short_cases"]) == set(CASES), "short validation missing")
        document(REPORT/"build.json", build)
    if remote["launch"]:
        document(REPORT/"launch.json", remote["launch"])
    configs = remote["configs"]
    if configs:
        check(set(configs) == {c+"-slots-0.cfg" for c in CASES}, "config list incomplete")
        cfgdir = REPORT / "configs"
        cfgdir.mkdir(exist_ok=True)
        for name, value in configs.items():
            publish(cfgdir/name, value.encode())
    old = read(CONTROLS)
    for key, row in rows.items():
        w, c = key.split("--")
        digest = row["output_sha256"]
        target = raw / (key+".json.gz")
        data = base64.b64decode(remote["raw"][key], validate=True) if key in remote["raw"] else target.read_bytes()
        check(len(data) <= 2<<20, "oversize compressed stats")
        plain = gzip.decompress(data)
        check(len(plain) <= 8<<20 and hashlib.sha256(plain).hexdigest() == digest, "output integrity")
        check(row["window"] == w and row["case"] == c and row["weight"] == WEIGHTS[w] and
              row["input_sha256"] == old[w+"-warm1"]["input_sha256"] and row["binary_sha256"] == build["binary_sha256"]
              and hashlib.sha256(configs[c+"-slots-0.cfg"].encode()).hexdigest() == row["config_sha256"], "run identity")
        summary = json.loads(plain)["summary"]
        verify_summary(summary, c)
        m = summary["measurement"]
        check(m["cycles"] == row["cycles"] and all(m[k] == n for k,n in row["workload"].items()) and
              row["cache_refusals"] == m["mmu"]["memory_port_rejections"] and
              row["peak_lines"] == summary["mmu"]["peak_memory"], "original counters differ")
        if not target.exists():
            publish(target, data)
        if c != "baseline":
            base = rows[w+"--baseline"]
            for field in ("workload","input_sha256","layout_sha256","binary_sha256"):
                check(row[field] == base[field], "mismatched paired field "+field)
    complete = len(rows) == len(keys)
    pairs = {k:rows[v["window"]+"--baseline"]["cycles"]/v["cycles"] for k,v in rows.items()}
    totals = {c:sum(WEIGHTS[w]*rows[w+"--"+c]["cycles"] for w in WINDOWS)
              for c in CASES if all(w+"--"+c in rows for w in WINDOWS)}
    results = dict(accepted=len(rows), planned=len(keys), rows=rows, speedup_vs_new_window_baseline=pairs,
                   weights=WEIGHTS, weighted_cycles=totals,
                   speedup_vs_new_weighted_baseline={c:totals["baseline"]/v for c,v in totals.items()})
    document(REPORT/"formal.json", results)
    if complete:
        weighted_report(totals)
    checkpoint=dict(lanes=remote["lanes"],failures=remote["failures"],accepted=len(rows),planned=len(keys))
    document(REPORT/"checkpoint.json", checkpoint)
    print(json.dumps(dict(accepted=len(rows),planned=len(keys),failures=list(remote["failures"]),
                          lanes={k:[v["status"],v.get("window"),v.get("case"),v.get("progress",{}).get("retired")]
                                 for k,v in remote["lanes"].items()})),flush=True)
    lanes = remote["lanes"]
    return set(lanes) == {"a","b","c"} and all(v["status"] in ("complete","incomplete") for v in lanes.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--identity", required=True, type=Path)
    parser.add_argument("--follow", action="store_true")
    args = parser.parse_args()
    while True:
        try:
            if update(args.identity) or not args.follow:
                break
        except (subprocess.SubprocessError, OSError):
            if not args.follow:
                raise
        time.sleep(60)
