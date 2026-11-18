"""Independently verify 14 small timing outputs against both new per-window controls."""
import argparse
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from group_profiles import BASE_BINARY,CASES,ROOT,WEIGHTS,check,load,matched,verify

REPO=ROOT.parents[1]
REPORT=REPO/"reports/champsim-l1-group-20261118"
BRANCH="codex/champsim-l1-group-20261118"
LOG=Path("docs/change-log/2026-11-18-champsim-l1-group.md")
REMOTE="""
import base64,gzip,json,pathlib,sys
r=pathlib.Path('/tmp/pim-l1-group-32b-20261118'); cached=set(sys.argv[1:])
read=lambda p:json.loads(p.read_bytes())
doc={k:read(r/(k+'.json')) for k in ('build','launch')}
audit=r/'entry-validation.json'
if audit.exists():doc['entry-validation']=read(audit)
doc.update(rows={},raw={},configs={p.name:p.read_text() for p in r.glob('compression*.cfg')},
           failures={p.stem:read(p) for p in (r/'failures').glob('*.json')},lanes={})
for p in (r/'lanes').glob('*.json'):
 state=read(p)
 if state.get('status')=='running':
  log=r/state['attempt']/'sim.log'
  if log.is_file():
   with log.open('rb') as f:
    f.seek(max(0,log.stat().st_size-16384))
    for l in f:
     if l.startswith(b'STAGE511_PROGRESS '):
      try:state['progress']=json.loads(l.split(b' ',1)[1])
      except ValueError:pass
 doc['lanes'][p.stem]=state
for p in (r/'results').glob('*.json'):
 row=read(p);doc['rows'][p.stem]=row
 if p.stem in cached:continue
 raw=(r/row['attempt']/'output.json').resolve()
 assert raw.is_relative_to(r/'attempts') and raw.stat().st_size<8*1024*1024
 doc['raw'][p.stem]=base64.b64encode(gzip.compress(raw.read_bytes(),mtime=0)).decode()
print(json.dumps(doc,separators=(',',':')))
"""

def publish(path, data):
    path.parent.mkdir(exist_ok=True,parents=True)
    if path.is_file() and path.read_bytes()==data:return
    temp=path.with_name(path.name+"."+str(os.getpid())+".tmp")
    temp.write_bytes(data);os.replace(temp,path)

def document(path,data):
    publish(path,(json.dumps(data,indent=2,sort_keys=True)+"\n").encode())

def compressed_summary(data,digest):
    check(len(data)<=2<<20,"compressed evidence exceeds 2 MiB")
    plain=gzip.decompress(data)
    check(len(plain)<=8<<20 and hashlib.sha256(plain).hexdigest()==digest,"evidence hash differs")
    return json.loads(plain)["summary"]

def weighted(rows):
    totals={}
    for w,weight in WEIGHTS.items():
        for c in CASES:
            r=rows[w+"--"+c]
            totals[c]=totals.get(c,0)+weight*r["cycles"]
            if c==CASES[0]:
                for key in ("baseline_cycles","leaf_only_cycles"):
                    totals[key]=totals.get(key,0)+weight*r[key]
    return totals

def report(totals, rows):
    base=totals["baseline_cycles"];leaf=totals["leaf_only_cycles"]
    compressed=totals["compression"];combined=totals["compression-release"]
    lines=["# 32B 七窗 L1 DTLB MSHR 压缩结果","",
           "采用四级页表、4 KiB 页、8/16 项 DTLB/STLB MSHR，取消 MMU 独立在途 PTE 行门限。"
           "四种配置都按下表的窗口权重累计测量周期，再用参考配置的总周期除以被测配置的总周期。","",
           "| 配置 | 加权周期 | 相对 8/16 基线 |","| --- | ---: | ---: |"]
    for label,value in (("基线",base),("仅 L1 压缩",compressed),("仅释放末级",leaf),("两者组合",combined)):
        lines.append(f"| {label} | {value:,} | {base/value:.6f}× |")
    lines.extend(["",f"已开启末级释放时，加入 L1 压缩的独立加速比为 {leaf/combined:.6f}×。"
                  f"已开启压缩时，加入末级释放为 {compressed/combined:.6f}×。","",
                  "## 按窗口配对","",
                  "| 窗口 | 权重 | 基线周期 | 仅压缩周期 | 仅释放周期 | 组合周期 | 仅压缩相对基线 | 组合相对基线 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for window, weight in WEIGHTS.items():
        first=rows[window+"--compression"]
        second=rows[window+"--compression-release"]
        original=first["baseline_cycles"]
        lines.append(f'| {window} | {weight} | {original:,} | {first["cycles"]:,} | {first["leaf_only_cycles"]:,} | '
                     f'{second["cycles"]:,} | {original/first["cycles"]:.6f}× | {original/second["cycles"]:.6f}× |')
    lines.extend(["","## 每个在用组条目记录了多少成员","",
                  "按窗口权重累计测量段的成员占用周期和组条目占用周期，再取二者的比值。"
                  "峰值覆盖预热和测量，各列分别取最大值。","",
                  "| 配置 | 每个在用组条目的平均成员数 | 组条目数峰值 | 未完成组成员数峰值 | 数据侧并发查询引用峰值 |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for case,label in (("compression","仅压缩"),("compression-release","压缩＋释放")):
        observed=[(weight,rows[window+"--"+case]) for window,weight in WEIGHTS.items()]
        member_cycles=sum(weight*r["groups"]["member_cycles"] for weight,r in observed)
        group_cycles=sum(weight*r["groups"]["group_entry_cycles"] for weight,r in observed)
        average=f"{member_cycles/group_cycles:.2f}" if group_cycles else "—"
        peak=[max(r["peaks"][field] for _,r in observed) for field in ("groups","members","shared_lookup_refs")]
        lines.append(f"| {label} | {average} | {peak[0]} | {peak[1]} | {peak[2]} |")
    lines.extend(["","入口窗口在测量段只执行 CPU 指令，保留其预热形成的状态和实际周期。"
                  "计时模型采用原查询端口与时延，比较覆盖固定物理条目数下的并发效果。","",
                  "[14 项逐窗证据与对应分母](formal.json) · [压缩原始输出](raw) · "
                  "[基线及仅末级释放的原始输出](https://github.com/fallsnow383hust-spec/pim-gemv-stack/tree/"
                  "b54d7d82d3149403291cc806013d5058ead03a1f/reports/champsim-pte-downstream-20261118/raw)"])
    publish(REPORT/"RESULTS.md",("\n".join(lines)+"\n").encode("utf-8"))

def update(identity,controls):
    keys={w+"--"+c for w in WEIGHTS for c in CASES}
    rawdir=REPORT/"raw";rawdir.mkdir(exist_ok=True,parents=True)
    cached=[p.name.removesuffix(".json.gz") for p in rawdir.glob("*.json.gz")]
    check(set(cached)<=keys,"unknown output in local evidence")
    args=["ssh","-T","-i",str(identity),"-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
          "-o","ConnectTimeout=12","pim-server","python3","-B","-",*cached]
    incoming=json.loads(subprocess.check_output(args,input=REMOTE.encode(),timeout=80))
    build=incoming["build"];rows=incoming["rows"];actual=load(controls/"formal.json")["rows"]
    check(build["status"]=="passed" and build["reference_binary"]==BASE_BINARY and
          set(build["short"])==set(CASES) and set(rows)<=keys,"unverified reference or case")
    document(REPORT/"build.json",build);document(REPORT/"launch.json",incoming["launch"])
    if "entry-validation" in incoming:
        document(REPORT/"entry-validation.json",incoming["entry-validation"])
    for c in CASES:
        cfg=incoming["configs"][c+".cfg"].encode()
        check(hashlib.sha256(cfg).hexdigest()==build["short"][c]["config_sha256"],"config hash")
        publish(REPORT/"configs"/(c+".cfg"),cfg)
    for key,r in rows.items():
        w,c=key.split("--")
        target=rawdir/(key+".json.gz")
        data=base64.b64decode(incoming["raw"][key],validate=True) if key in incoming["raw"] else target.read_bytes()
        s=compressed_summary(data,r["output_sha256"]);verify(s,c)
        check(r["window"]==w and r["case"]==c and r["weight"]==WEIGHTS[w] and
              r["binary_sha256"]==build["binary_sha256"] and r["config_sha256"]==build["short"][c]["config_sha256"] and
              r["cycles"]==s["measurement"]["cycles"] and r["groups"]==s["measurement"]["mmu"]["l1_stride_compression"]
              and r["peaks"]==s["mmu"]["l1_stride_peaks"],"exported metrics differ from raw")
        for other,name in (("baseline","baseline"),("leaf-release","leaf_only")):
            control=actual[w+"--"+other]
            check(control["output_sha256"]==r[name+"_sha256"] and control["input_sha256"]==r["input_sha256"] and
                  control["cycles"]==r[name+"_cycles"] and control["layout_sha256"]==r["layout_sha256"] and
                  control["binary_sha256"]==BASE_BINARY,"unmatched reference receipt")
            prior=compressed_summary((controls/"raw"/(w+"--"+other+".json.gz")).read_bytes(),control["output_sha256"])
            matched(s,prior)
        if not target.exists():publish(target,data)
    result=dict(accepted=len(rows),planned=14,weights=WEIGHTS,rows=rows)
    if len(rows)==14:
        result["weighted_cycles"]=weighted(rows)
        report(result["weighted_cycles"],rows)
    document(REPORT/"formal.json",result)
    lanes=incoming["lanes"];fail=incoming["failures"]
    document(REPORT/"checkpoint.json",dict(accepted=len(rows),planned=14,lanes=lanes,failures=fail))
    print(json.dumps(dict(accepted=len(rows),planned=14,failures=list(fail),
          lanes={k:[v["status"],v.get("window"),v.get("case"),v.get("progress",{}).get("retired")] for k,v in lanes.items()})),flush=True)
    return set(lanes)=={"a","b","c"} and all(r["status"] in ("complete","incomplete") for r in lanes.values())

def git(*args):
    return subprocess.check_output(["git",*args],cwd=REPO,text=True,encoding="utf-8").strip()

def close():
    result=load(REPORT/"formal.json")
    check(result["accepted"]==14 and git("branch","--show-current")==BRANCH and
          git("remote","get-url","origin")=="https://github.com/fallsnow383hust-spec/pim-gemv-stack.git",
          "only this completed batch can be archived")
    totals=result["weighted_cycles"];base=totals["baseline_cycles"]
    note=(f'七窗的 14/14 项正式实验于 {max(r["time"] for r in result["rows"].values())} 验收。'
          f'仅 L1 压缩 {base/totals["compression"]:.6f}×，压缩加末级释放 {base/totals["compression-release"]:.6f}×，'
          f'相对已开启末级释放的独立压缩增益为 {totals["leaf_only_cycles"]/totals["compression-release"]:.6f}×。')
    files=[LOG,Path("CHANGELOG.md"),*((REPORT/f).relative_to(REPO) for f in ("RESULTS.md","formal.json","checkpoint.json")),
           *((REPORT/"raw"/(k+".json.gz")).relative_to(REPO) for k in result["rows"])]
    names=[p.as_posix() for p in files]
    check(set(git("diff","--cached","--name-only").splitlines())<=set(names),"unrelated staged changes")
    log=REPO/LOG
    if note not in log.read_text(encoding="utf-8"):
        with log.open("a",encoding="utf-8") as out:
            out.write("\n## 七窗正式结果\n\n"+note+"[逐项与加权结果](../../reports/champsim-l1-group-20261118/RESULTS.md)\n")
    index=REPO/"CHANGELOG.md";text=index.read_text(encoding="utf-8")
    anchor="## 2026-11-18 — ChampSim 七窗 L1 DTLB MSHR 压缩与末级释放"
    check(text.count(anchor)==1,"missing changelog entry")
    if note not in text:index.write_text(text.replace(anchor,anchor+"\n\n"+note),encoding="utf-8")
    git("add","--",*names)
    if git("diff","--cached","--name-only"):
        git("diff","--cached","--check");git("commit","-m","Archive 14 paired ChampSim L1 compression measurements","--",*names)
    conn=["-c","http.proxy=http://127.0.0.1:7897"];ref="refs/heads/"+BRANCH
    git(*conn,"push","origin","HEAD:"+ref)
    check(git(*conn,"ls-remote","--heads","origin",ref).split()[0]==git("rev-parse","HEAD"),"remote tip")
    print("archived",git("rev-parse","HEAD"),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--identity",type=Path,required=True);p.add_argument("--controls",type=Path,required=True)
    p.add_argument("--follow",action="store_true");p.add_argument("--sync-complete",action="store_true")
    a=p.parse_args()
    while True:
        try:
            if update(a.identity,a.controls):
                if a.sync_complete:close()
                break
            if not a.follow:break
        except (subprocess.SubprocessError,OSError) as exc:
            if not a.follow:raise
            print(str(exc),flush=True)
        time.sleep(60)
