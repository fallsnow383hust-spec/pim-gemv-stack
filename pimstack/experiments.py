"""Gated experiments with machine-readable evidence and Chinese reports."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
import json
import platform
from pathlib import Path
import subprocess
import sys
import traceback
import unittest

import numpy as np

from .isa import execute_instruction_reference
from .model import GemvProblem, HardwareContext, PagePolicy
from .pipeline import generate_trace_bundle
from .plan import compile_plan
from .runtime import PIMRuntime, allocate_runtime_buffers, dense_reference_from_storage
from .trace import write_trace
from .validation import validate_trace


def source_identity(root: Path) -> dict:
    hashes = {}
    for folder in ("pimstack", "tests", "configs", "scripts", "native"):
        for path in sorted((root / folder).rglob("*")):
            if path.is_file() and (path.suffix in (".py", ".json", ".sh", ".h", ".cc", ".md", ".patch") or path.name == "CMakeLists.txt"):
                hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
    return {"git_head": git.stdout.strip() if git.returncode == 0 else None,
            "source_sha256": digest, "files": hashes}


def stage1(output: str | Path, artifact_dir: str | Path) -> dict:
    root = Path(__file__).resolve().parents[1]
    output, artifacts = Path(output), Path(artifact_dir)
    output.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    result = {
        "stage": 1, "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "ZMM-pair ISA semantics, lowering, numerical validation and address ground truth",
        "environment": {"platform": platform.platform(), "python": platform.python_version(),
                        "numpy": np.__version__, "executable": sys.executable, "host": platform.node()},
        "source": source_identity(root), "cases": [], "bundles": [],
        "not_validated": ["CPU OoO timing", "MMU timing", "PIM physical placement", "PIM latency/II",
                          "native PIM execution", "complete LLM trace", "translation prefetch performance"],
    }
    log = io.StringIO()
    failure = None
    try:
        suite = unittest.TestLoader().discover(str(root / "tests"), pattern="test*.py")
        checked = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
        result["unit_tests"] = {"run": checked.testsRun, "failures": len(checked.failures),
                                "errors": len(checked.errors), "skipped": len(checked.skipped)}
        if not checked.wasSuccessful():
            raise RuntimeError("stage gate failed: unit tests")
        shapes = [(17, 29), (32, 32), (64, 64), (37, 65), (33, 129), (65, 161)]
        for m, k in shapes:
            signatures = []
            for r in (1, 2, 4, 8):
                for beta in (0.0, 1.0):
                    seed = m * 1000 + k
                    rng = np.random.default_rng(seed)
                    problem, hw = GemvProblem(m, k, beta=beta), HardwareContext(pacc_registers=r)
                    buffers = allocate_runtime_buffers(problem, hw,
                        matrix=rng.normal(0, .25, (m, k)).astype(np.float32),
                        vector=rng.normal(0, .25, m).astype(np.float32),
                        result=rng.normal(0, .25, k).astype(np.float32))
                    rt = PIMRuntime(compile_plan(problem, hw), buffers)
                    golden = dense_reference_from_storage(buffers)
                    actual = execute_instruction_reference(rt)
                    if not np.array_equal(actual.view(np.uint32), golden.view(np.uint32)):
                        raise AssertionError(f"numerical mismatch M={m} K={k} R={r} beta={beta}")
                    path = artifacts / f"m{m}_k{k}_r{r}_b{int(beta)}_4k.jsonl"
                    case = validate_trace(write_trace(rt, path))
                    case.update(numerically_checked=True, seed=seed, trace=str(path),
                                output_sha256=hashlib.sha256(actual.tobytes()).hexdigest())
                    result["cases"].append(case)
                    signatures.append((beta, case["output_sha256"]))
            for beta in (0.0, 1.0):
                if len({h for b, h in signatures if b == beta}) != 1:
                    raise AssertionError("blocking factor changed output bits")
        # Closed-form page fanout: for M=4096, each column is 8192B apart;
        # 32 matrix pages plus vector on 4KB, matrix+vector on huge pages.
        for m, k in ((4096, 64), (11008, 64), (4103, 33)):
            for policy in PagePolicy:
                hw = HardwareContext(pacc_registers=4)
                problem = GemvProblem(m, k)
                rt = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True), page_policy=policy)
                path = artifacts / f"m{m}_k{k}_r4_{policy.value}.jsonl"
                case = validate_trace(write_trace(rt, path))
                case.update(numerically_checked=False, validation="address-only", trace=str(path))
                if m == 4096:
                    expected = {"33": 256} if policy == PagePolicy.BASE_4K else {"2": 256}
                    # Mixed policy keeps a <2MB matrix in 4KB pages.
                    if policy == PagePolicy.MIXED:
                        expected = {"33": 256}
                    if case["pim_unique_page_fanout"] != expected:
                        raise AssertionError("closed-form page fanout mismatch")
                result["cases"].append(case)
        for beta in (0.0, 1.0):
            bundle = generate_trace_bundle(m=37, k=161, pacc_registers=4, beta=beta, check=True,
                output=artifacts / f"walkthrough_m37_k161_b{int(beta)}.jsonl")
            result["bundles"].append({"trace": str(bundle.trace), "assembly": str(bundle.assembly),
                                      "pcmap": str(bundle.pc_map_csv), "explanation": str(bundle.explanation)})
            validate_trace(bundle.trace)
        result["status"] = "passed"
    except Exception as exc:
        failure = exc
        result["status"] = "failed"
        result["failure"] = traceback.format_exc()
    (output / "tests.log").write_text(log.getvalue(), encoding="utf-8")
    (output / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    numerical = sum(c.get("numerically_checked", False) for c in result["cases"])
    tests = result.get("unit_tests", {})
    lines = [
        "# 第1阶段：ZMM ISA 与地址 trace 正确性报告", "",
        f"状态：**{result['status']}**。本报告由代码运行自动生成。", "",
        f"运行时间（UTC）：{result['created_utc']}。环境：{result['environment']['platform']}；Python {platform.python_version()}；NumPy {np.__version__}。", "",
        f"单元测试：{tests.get('run', 0)} 项；失败 {tests.get('failures', 0)}；错误 {tests.get('errors', 0)}。",
        f"实验验收：{len(result['cases'])} 个 case，其中 {numerical} 个进行了数值校验，其余只检查地址。", "",
        "## 本阶段实现", "",
        "- 每个逻辑累加块映射到两个512-bit ZMM；一条 PIM 指令读写这两个寄存器。",
        "- R=1/2/4/8 对应2/4/8/16个累加 ZMM；zmm30用作最终转换临时寄存器。",
        "- 初始化、beta=1的BF16扩展、FP32→BF16转换和最终存储均展开为独立事件。",
        "- 每个源 ZMM 都记录 RAW 生产者；一个 PIM 事件仍只有一个退休单位。",
        "- 固定 column-major、M方向分块归约、K方向有限寄存器 blocking。",
        "- matrix/vector 地址从基址和stride重新派生，与独立存储布局产生的ground truth逐项对照。", "",
        "## 通过的正确性证据", "",
        "随机BF16输入下，双ZMM执行器与原逻辑累加模型比较最终输出bit；不同R的结果必须一致。另用整数数据逐元素求和验证索引与输出顺序，避免只用相同BLAS路径自证。",
        "专门测试累加1、1/256、1/256，确保得到1+1/128，能发现逐tile误转换BF16。篡改地址、RAW生产者、转换源顺序和事件顺序都必须被validator拒绝。", "",
        "Intel转换顺序：VCVTNE2PS2BF16 dst, high, low；第二个源进入结果低半部。测试覆盖NaN、Infinity和FP32 denormal转signed zero。PIM内点积树及特殊值传播尚未定义为真实AiM行为。", "",
        "## 地址证据（无时序）", "",
        "| M×K | 页面策略 | PIM条数 | 每条PIM的unique pages分布（含vector） |",
        "|---|---|---:|---|",
    ]
    for c in result["cases"]:
        if c.get("validation") == "address-only":
            lines.append(f"| {c['m']}×{c['k']} | {c['page_policy']} | {c['pim_instructions']} | {c['pim_unique_page_fanout']} |")
    lines += ["", "M=4096时LDM×2=8192B：4KB下32列各落在不同页，再加vector共33页。",
              "矩阵仅512KiB，2MB/1GB策略把矩阵放在一个大页，vector在独立页，因此是2页；mixed只对完整大页覆盖区间使用大页，此例仍用4KB。",
              "这些页面是可控replay映射，未申请服务器操作系统huge pages，也未测实际TLB。", "",
              "## 现阶段不能声称的结果", "",
              "本阶段没有CPU OoO/MMU时序、没有预取收益或LLM speedup。1个rob_entries字段是下一阶段的模型契约，尚未由ROB模拟器验证。",
              "trace是算子计算片段：GPR地址运算、loop branch、mask/config setup为外部输入，不能直接当完整CPU trace计算IPC。",
              "ZMM替代累加架构状态，但若保留新持久TILECFG仍需定义上下文保存；旧累加值如何到PIM或在哪里执行跨tile加法，以及权重PA placement，都留给硬件接入阶段明确。", "",
              "## 阶段门槛与后续", "",
              "阶段2：固定ChampSim版本；实现并测试独立MMU时序（hit latency、walk层数、MSHR、PTW、PSC、prefetch buffer及资源仲裁）。",
              "阶段3：一条PIM+两个ZMM依赖+批量翻译+固定执行黑盒；验证translation与累加依赖解耦、无重复stall归因。",
              "阶段4：demand/next-page/stride/adjacent-PTE和PIM-aware对比，之后才考虑Pythia移植。",
              "阶段5：Pin/marker完整CPU+PIM trace与PIM latency/II敏感性。每阶段均须有通过的测试和独立报告。", "",
              "复现命令：`python -m pimstack experiment --stage 1 --output reports/stage1 --artifacts artifacts/stage1`。",
              "验证已有trace：`python -m pimstack validate --trace <file.jsonl>`。", "",
              f"源码指纹：`{result['source']['source_sha256']}`。详细数值见同目录results.json，测试日志见tests.log。", "",
              "参考：[Intel VCVTNE2PS2BF16指令语义](https://cdrdv2-public.intel.com/671110/325383-sdm-vol-2abcd.pdf)。"]
    if failure is not None:
        lines += ["", "失败原因：", "```text", result["failure"], "```"]
    (output / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if failure is not None:
        raise RuntimeError(f"stage1 failed; inspect {output / 'REPORT.md'}") from failure
    return {"stage": 1, "status": result["status"], "unit_tests": tests,
            "cases": len(result["cases"]), "report": str(output / "REPORT.md")}
