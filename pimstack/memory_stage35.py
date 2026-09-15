"""Stage 3.5 gate: real ChampSim cache/DRAM path shared by PTE and CPU data."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import traceback

from .experiments import source_identity
from .mmu_stage2 import native_config
from .model import GemvProblem, HardwareContext, PagePolicy
from .ooo_stage3 import CHAMPSIM_STAGE2, validate_audit
from .plan import compile_plan
from .runtime import PIMRuntime, allocate_runtime_buffers
from .trace import write_trace
from .validation import validate_trace


def _cache_accesses(level: dict) -> int:
    return sum(level[key] for key in ("translation_hits", "translation_misses", "data_hits", "data_misses"))


def stage35(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
            champsim_deps: str | Path, profile_path: str | Path | None = None) -> dict:
    root = Path(__file__).resolve().parents[1]
    out, artifacts, champ, deps = map(lambda p: Path(p).resolve(), (output, artifact_dir, champsim_root, champsim_deps))
    out.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    result = {
        "stage": "3.5", "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": source_identity(root),
        "environment": {"host": platform.node(), "platform": platform.platform(), "python": sys.version},
        "scope": "controlled compute slice with shared ChampSim PTE/CPU-data cache and DRAM resources",
        "commands": [], "cases": [],
        "not_validated": ["complete CPU/LLM workload trace", "PIM matrix/vector data service time",
                          "OS page-fault recovery", "wrong-path PIM execution", "translation-prefetch benefit"],
    }

    def run(command, name, cwd=root, timeout=900):
        completed = subprocess.run([str(x) for x in command], cwd=cwd, capture_output=True, text=True, timeout=timeout)
        (out / f"{name}.log").write_text(
            "$ " + " ".join(map(str, command)) + "\n" + completed.stdout + "\nSTDERR:\n" + completed.stderr,
            encoding="utf-8")
        result["commands"].append({"name": name, "command": list(map(str, command)), "exit_code": completed.returncode})
        if completed.returncode:
            raise RuntimeError(f"stage3.5 gate failed: {name}; see {out / (name + '.log')}")
        return completed

    error = None
    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 3.5 native acceptance requires the configured Linux server")
        profile = json.loads(Path(profile_path or root / "configs/stage35_shared_hierarchy.json").read_text(encoding="utf-8"))
        if not profile.get("memory_hierarchy", {}).get("enabled"):
            raise ValueError("Stage 3.5 profile must enable the shared memory hierarchy")
        if profile["pim"].get("ideal_translation"):
            raise ValueError("Stage 3.5 acceptance must use demand translation, not an oracle")
        result["profile"] = profile
        result["champsim"] = {
            "base_commit": CHAMPSIM_STAGE2, "path": str(champ),
            "head": run(["git", "rev-parse", "HEAD"], "champsim_head", cwd=champ).stdout.strip(),
        }
        run(["git", "merge-base", "--is-ancestor", CHAMPSIM_STAGE2, "HEAD"], "champsim_base", cwd=champ)
        patch = run(["git", "diff", CHAMPSIM_STAGE2, "--", "inc", "src"], "core_patch", cwd=champ).stdout
        expected = (root / "native/champsim_stage3/core.patch").read_text(encoding="utf-8")
        if patch.strip() != expected.strip():
            raise ValueError("actual ChampSim core differs from the reviewed Stage 3 patch")
        hashes = {}
        for canonical, target in ((root / "native/mmu", champ / "pim_mmu"),
                                  (root / "native/champsim_stage3", champ / "pim_stage3")):
            for source in canonical.iterdir():
                if not source.is_file():
                    continue
                data = source.read_bytes().replace(b"\r\n", b"\n")
                copied = target / source.name
                if not copied.is_file() or copied.read_bytes().replace(b"\r\n", b"\n") != data:
                    raise ValueError(f"module copy mismatch: {copied}")
                hashes[str(copied.relative_to(champ))] = hashlib.sha256(data).hexdigest()
        result["champsim"]["module_hashes"] = hashes
        result["environment"]["compiler"] = run(["c++", "--version"], "compiler").stdout.splitlines()[0]
        run(["lscpu"], "cpu")

        for mode in ("release", "sanitizers"):
            build = artifacts / f"build-{mode}"
            run(["cmake", "-S", root / "native/champsim_stage3", "-B", build,
                 f"-DCHAMPSIM_ROOT={champ}", f"-DCHAMPSIM_DEPS={deps}",
                 "-DCMAKE_BUILD_TYPE=Release" if mode == "release" else "-DCMAKE_BUILD_TYPE=Debug",
                 f"-DPIM_STAGE3_SANITIZE={'ON' if mode == 'sanitizers' else 'OFF'}"], f"configure_{mode}")
            run(["cmake", "--build", build, "-j", "4"], f"build_{mode}")
            tests = run([build / "pim_ooo", "--self-test"], f"native_tests_{mode}").stdout
            passed = [line.split("\t")[1] for line in tests.splitlines() if line.startswith("PASS\t")]
            required = {"multi_address_group_has_no_cross_instruction_round_robin",
                        "group_owner_survives_DTLB_ingress_backpressure",
                        "stage4_perfect_L1_keeps_one_cycle_and_submission_width"}
            if not required.issubset(passed) or "FAIL\t" in tests:
                raise AssertionError("Stage 3.5 native self-tests incomplete or failed")
            result[f"native_tests_{mode}"] = passed
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")

        mmu_profile = json.loads((root / "configs/xeon6_mmu_baseline.json").read_text(encoding="utf-8"))
        config_values = native_config(mmu_profile)
        mmu_config = artifacts / "mmu.config"
        mmu_config.write_text("".join(f"{key} {value}\n" for key, value in sorted(config_values.items())), encoding="utf-8")
        profile_file = artifacts / "shared_hierarchy.json"
        profile_file.write_text(json.dumps(profile, indent=2), encoding="utf-8")
        binary = artifacts / "build-release/pim_ooo"

        for m, k in ((37, 65), (4096, 64), (8193, 129)):
            for policy in PagePolicy:
                for pairs in (1, 4):
                    name = f"m{m}_k{k}_r{pairs}_{policy.value}"
                    problem, hw = GemvProblem(m, k, beta=1.0), HardwareContext(pacc_registers=pairs)
                    runtime = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True), page_policy=policy)
                    trace_path = write_trace(runtime, artifacts / f"{name}.jsonl")
                    validate_trace(trace_path)
                    audit_path = artifacts / f"{name}.audit.json"
                    run([binary, profile_file, mmu_config, trace_path, audit_path], f"run_{name}")
                    audit = json.loads(audit_path.read_text(encoding="utf-8"))
                    checked = validate_audit(trace_path, audit, profile)
                    summary, hierarchy = audit["summary"], audit["summary"]["memory_hierarchy"]
                    if summary["dtlb_ingress_block_cycles"] != 0:
                        raise AssertionError("MMU transport-retention bound became an undocumented timing bottleneck")
                    if hierarchy["pte_issued"] != hierarchy["pte_completed"] or hierarchy["pte_issued"] != summary["mmu"]["memory_transactions"]:
                        raise AssertionError("PTE request/response/hierarchy conservation failed")
                    if hierarchy["l1d"]["translation_hits"] + hierarchy["l1d"]["translation_misses"] != hierarchy["pte_issued"]:
                        raise AssertionError("PTE requests bypassed or duplicated at shared L1D")
                    if hierarchy["data_completed"] != summary["data_responses"] or hierarchy["data_issued"] > hierarchy["data_completed"]:
                        raise AssertionError("CPU data hierarchy conservation failed")
                    if summary["mmu"]["memory_latency_sum"] != hierarchy["pte_latency_sum"]:
                        raise AssertionError("MMU and cache hierarchy disagree on PTE latency")
                    result["cases"].append({"name": name, "m": m, "k": k, "pairs": pairs,
                        "page_policy": policy.value, "validation": checked, "summary": summary})

        selected = artifacts / "m37_k65_r4_4k.jsonl"
        first = artifacts / "deterministic_a.audit.json"
        second = artifacts / "deterministic_b.audit.json"
        run([binary, profile_file, mmu_config, selected, first], "deterministic_a")
        run([binary, profile_file, mmu_config, selected, second], "deterministic_b")
        if first.read_bytes() != second.read_bytes():
            raise AssertionError("shared hierarchy replay is not deterministic")
        sanitizer_audit = artifacts / "sanitizer.audit.json"
        run([artifacts / "build-sanitizers/pim_ooo", profile_file, mmu_config, selected, sanitizer_audit], "sanitizer_replay")
        if json.loads(sanitizer_audit.read_text()) != json.loads(first.read_text()):
            raise AssertionError("Release and sanitizer shared-hierarchy results differ")

        old_build = artifacts / "mmu-regression"
        run(["cmake", "-S", root / "native/mmu", "-B", old_build, "-DCMAKE_BUILD_TYPE=Debug"], "mmu_configure")
        run(["cmake", "--build", old_build, "-j", "4"], "mmu_build")
        run(["ctest", "--test-dir", old_build, "--output-on-failure"], "mmu_regression")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")

        totals = {"instructions": 0, "translations": 0, "data_accesses": 0, "pte_lines": 0,
                  "l1d_pte_hits": 0, "l1d_pte_misses": 0, "llc_pte_misses": 0, "dram_reads": 0}
        for case in result["cases"]:
            checked, h = case["validation"], case["summary"]["memory_hierarchy"]
            totals["instructions"] += checked["instructions"]
            totals["translations"] += checked["translations"]
            totals["data_accesses"] += checked["data_accesses"]
            totals["pte_lines"] += h["pte_issued"]
            totals["l1d_pte_hits"] += h["l1d"]["translation_hits"]
            totals["l1d_pte_misses"] += h["l1d"]["translation_misses"]
            totals["llc_pte_misses"] += h["llc"]["translation_misses"]
            totals["dram_reads"] += h["dram"]["read_row_hits"] + h["dram"]["read_row_misses"]
        result["summary"] = {"native_tests_per_build": len(result["native_tests_release"]), "build_modes": 2,
            "traces": len(result["cases"]), "deterministic_replay": True,
            "release_sanitizer_match": True, **totals}
        result["status"] = "passed"
    except Exception as exc:
        error = exc
        result["status"] = "failed"
        result["error"] = traceback.format_exc()

    (out / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = result.get("summary", {})
    lines = [
        "# Stage 3.5：PTE与CPU数据共享Cache/DRAM验收", "",
        f"状态：**{result['status']}**；运行节点：`{platform.node()}`。", "",
        "本阶段把PTW产生的64B PTE物理cache-line接入ChampSim的L1D→L2→LLC→DRAM，",
        "CPU结果load/store从独立入口进入同一L1D，因此二者共享端口、MSHR、下游队列和DRAM资源。", "",
        "## 已验证", "",
        f"- Release与ASan/UBSan各通过 {summary.get('native_tests_per_build', 0)} 项原生契约测试。",
        f"- 回放 {summary.get('traces', 0)} 条shape/page/blocking trace，独立核对 {summary.get('translations', 0)} 次VA→PA与 {summary.get('data_accesses', 0)} 次CPU cache-line访问。",
        "- MMU的固定PTE延迟参数在共享层次模式下不参与时序；PTE完成时间完全来自cache/DRAM返回。",
        "- 64B PTE行驻留cache，但不会自动生成相邻TLB翻译；清空TLB/PSC后，相邻页仍必须walk，同时可命中已有PTE行。",
        "- PTE请求、cache入口、MMU响应逐项守恒；Release与sanitizer结果一致，重复回放bit-identical。", "",
        "- 1088项MMU传输保留容量只承载PIM TQ已派生的请求；所有case均要求其阻塞周期为0，避免它取代显式DTLB/MSHR/PTW资源成为假瓶颈。", "",
        "## 聚合流量（验收trace，不是最终benchmark结论）", "",
        "```json", json.dumps(summary, indent=2, ensure_ascii=False), "```", "",
        "每个case的L1D/L2/LLC translation/data hit/miss、PTE延迟、DRAM row hit/miss与拥塞计数见results.json。", "",
        "## 本阶段边界", "",
        "没有启用任何翻译预取器。PIM矩阵/向量的数据服务仍是固定计算黑盒，不进入CPU cache；",
        "共享层次只回答页表访问与普通CPU数据之间的资源干扰。输入仍是GEMV compute slice，不代表完整LLM执行。", "",
        "下一阶段才能在完全相同的指令、地址、cache/DRAM资源上加入demand-only、next-page、stride及adjacent-PTE翻译预取策略。", "",
        "复现命令见`scripts/run_stage35.sh`；详细日志与源码指纹见同目录results.json。", "",
    ]
    if error:
        lines += ["```text", result["error"], "```", ""]
    (out / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    if error:
        raise error
    return {"stage": "3.5", "status": "passed", "report": str(out / "REPORT.md"), **summary}
