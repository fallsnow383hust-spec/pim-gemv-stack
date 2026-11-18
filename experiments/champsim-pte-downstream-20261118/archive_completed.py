"""Close the finite 49-case run after independent receipt verification."""
import argparse
from pathlib import Path
import subprocess
import time

from collect import REPO, REPORT, read, update
from profiles import CASES, WINDOWS, check

BRANCH = "codex/champsim-pte-downstream-20261118"
LOG = Path("docs/change-log/2026-11-18-champsim-pte-downstream.md")
REPORT_PATH = REPORT.relative_to(REPO)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO, text=True, encoding="utf-8").strip()


def close():
    results = read(REPORT/"formal.json")
    check(results["accepted"] == results["planned"] == len(CASES)*len(WINDOWS) == 49 and
          set(results["weighted_cycles"]) == set(CASES), "49 paired outputs required for closure")
    check(git("branch","--show-current") == BRANCH and
          git("remote","get-url","origin") == "https://github.com/fallsnow383hust-spec/pim-gemv-stack.git",
          "wrong branch or remote")
    artifacts = [LOG, Path("CHANGELOG.md"), REPORT_PATH/"RESULTS.md", REPORT_PATH/"formal.json",
                 REPORT_PATH/"checkpoint.json", *(REPORT_PATH/"raw"/(w+"--"+c+".json.gz") for w in WINDOWS for c in CASES)]
    allowed = {p.as_posix() for p in artifacts}
    check(set(git("diff","--cached","--name-only").splitlines()) <= allowed, "unrelated staged paths")
    totals = results["weighted_cycles"]
    when = max(r["time"] for r in results["rows"].values())
    summary = (f"49/49 次正式重测于 {when} 完成。新基线加权 {totals['baseline']:,} 周期；"
               f"仅末级释放 {totals['baseline']/totals['leaf-release']:.6f}×，"
               f"两级数据 MSHR 扩容加末级释放 {totals['baseline']/totals['mshr-release']:.6f}×。")
    path = REPO/LOG
    text = path.read_text(encoding="utf-8")
    if "## 49 项正式重测结果" not in text:
        with path.open("a",encoding="utf-8") as output:
            output.write("\n## 49 项正式重测结果\n\n"+summary+
                         "[正式配对结果](../../reports/champsim-pte-downstream-20261118/RESULTS.md)\n")
    index = REPO/"CHANGELOG.md"
    content = index.read_text(encoding="utf-8")
    head = "## 2026-11-18 — 取消 MMU 独立在途 PTE 行门限，重新配对 32B 基线与 Oracle"
    check(content.count(head) == 1, "campaign index missing")
    if summary not in content:
        index.write_text(content.replace(head,head+"\n\n"+summary),encoding="utf-8")
    names = [p.as_posix() for p in artifacts]
    git("add","--",*names)
    if git("diff","--cached","--name-only"):
        git("diff","--cached","--check")
        git("commit","-m","Archive all 49 paired 32B downstream-limited PTE results","--",*names)
    ref = "refs/heads/"+BRANCH
    remote = ["-c","http.proxy=http://127.0.0.1:7897"]
    git(*remote,"push","origin","HEAD:"+ref)
    check(git(*remote,"ls-remote","--heads","origin",ref).split()[0] == git("rev-parse","HEAD"),
          "remote tip differs from local result")
    print("archived",git("rev-parse","HEAD"),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--identity",required=True,type=Path)
    args = parser.parse_args()
    while True:
        try:
            finished=update(args.identity)
        except (subprocess.SubprocessError,OSError) as error:
            print(str(error),flush=True)
            finished=False
        if finished:
            for attempt in range(3):
                try:
                    close()
                    break
                except subprocess.SubprocessError:
                    if attempt == 2:
                        raise
                    time.sleep(30)
            break
        time.sleep(60)
