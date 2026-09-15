# 多地址 PIM 指令的翻译注入修正与验收

状态：服务器 Stage 3.5 和 Stage 4 均已通过。此报告对应 `codex/stage4-multi-address-dispatch` 分支；旧 `stage35-server` / `stage4-server` 周期与预取结论因跨指令逐 VA round-robin 而废止，历史文件保留但不可用于论文。新结果在 `stage35-multi-address-server` / `stage4-multi-address-server`，不会覆盖旧结果。

## 指令与 DTLB 接口语义

一条 PIM 指令仍只占一个架构指令、一个 ROB 项、一个 PIM translation-queue 项；它不是 33 条架构 load。矩阵 VA、向量 VA、LDM 与 valid M/K 配置就绪后，内部派生最多 32 段 64B 矩阵列地址加 1 段 64B 向量地址；跨 4KB 边界时进一步拆段。每个派生地址都需按自己的 VA 取得 PA，所有翻译完成之后 PIM 指令才可执行。两个已有架构 ZMM 的结果在一次完成动作中同时有效，并由这同一条指令提交。

主配置用同一个 `l1_dtlb=4/cycle` 参数约束指令子地址提交和 L1 DTLB 查询；1/2/4/8/33 是敏感性，不将 1/cycle 误写成真实 Xeon 6 参数。当前最早的合格多地址指令连续注入其子地址，直到整组提交结束；下一条指令可以利用结束周期剩余的 DTLB slot。已提交的不同指令的翻译可以并发在途，因此“连续注入”并不意味着“等 A 全部翻译完成再开始 B”。DTLB 入口若反压，当前组保持所有权并重试，不切换为 A/B/A。原翻译 `cursor_` / per-VA round-robin 已删除。

`native/mmu/README.md` 的资源表描述 C++ 模块的 standalone 构造默认值（包括 1 lookup/cycle、32 项 ingress），不是这次服务器论文 profile；后者必须读取 `configs/xeon6_mmu_baseline.json` 和每个 case 存档的 `.mmu.config`。两个层次不应混用。

MMU 的 `ingress_requests` 是仿真器传输保留容量，不当作新的硬件瓶颈。主配置按 32 项 PIM TQ × 每项 34 个保留请求设置为 1088；TQ=64 敏感性按 `34×64=2176` 同步派生。Stage 3.5 与 Stage 4 所有 case 均强制检查其阻塞周期为 0。显式 L1/STLB MSHR、PTW pending queue、walker、PTE cache/DRAM 资源仍保留有限容量和真实竞争。这个保留容量不是 Xeon 6 微架构规格，亦不是翻译预取器容量。

## 定向正确性证据

- O3/PIM 原生测试：25/25，包含跨指令不交错、入口反压时组所有权不变、同周期剩余 slot 可交给下一组，以及 33 地址在 4-wide perfect-L1 下恰好 9 周期注入和每地址 1-cycle 返回。
- MMU 原生测试：43/43，包含拒绝旧 `pim_column` 配置与抑制当前指令已知 sibling VPN；Python 回归：26/26。
- 独立 Python audit 不依赖 native 的“组连续”声明，而按全局 `submission_order`、每条指令 `translation_issue_start/done/span`、逐周期请求数和最后翻译完成时间重新核对。它要求每条指令地址序号连续、全局无重复或缺号、每周期请求数不超过共享 DTLB 宽度、PIM issue 严格晚于全部翻译。代表性 `8193×129 / r4 / 4KB` 中，所有完整 33-address PIM 指令的注入跨度均为 9 周期。
- Release 与 ASan/UBSan、重复回放、指令/地址/PA 守恒均通过。Stage 3.5 回放 24 条 trace、344400 次翻译；Stage 4 运行 26 条 trace / 148 个配置，并与新版 Stage 3.5 的 24 个 demand-only audit 精确回归。

## 修正后的初步性能解释（仅 compute slice）

`8193×129 / r4 / 4KB` 的无预取基线为 22355 modeled cycles；perfect-L1 为 17293。共享 DTLB 宽度从 4 增到 33 时，无预取仅从 22355 降到 22311，说明 4-wide 以上的剩余等待不能再归因于入口宽度。1-wide 时则为 46109，表明过窄入口确实会串行化。该基线有 525 次 demand walk、13557 个 L1 DTLB MSHR-full cycles 和 4490 个 walker-saturated cycles；PTW pending queue full 为 0。因此这个特定配置下应重点观察 L1 miss handling / walker 竞争，而不是宣称 PTW queue 已主导。

同一 case 的 next-page 尽管把 demand walks 从 525 降到 328，却引入 201 次 prefetch walk，周期恶化到 22746；相邻 PTE 不引入新的 walk，降至 22240。预取减少 demand walk 数不自动意味着关键 demand 更早完成。另一压力 case `4096×2048 / r4 / 4KB` 的无预取为 149300，PC-stride 主距离 4 为 141421（约 5.28%）；distance=8 为 137178（约 8.12%）。它展示了策略和预取距离可能显著影响受控 trace，但不得外推成真实 LLM 端到端加速。逐 ticket 的 timely/late/unused、需求与预取 walk、PTE/cache/DRAM 竞争和每指令时间在新版 `results.json` 与服务器 audit 中可复查。

## 论文边界与复现

这里的 ChampSim 是实际 O3_CPU 路径加自定义 PIM record reader；输入是 GEMV compute slice，不包含完整 LLM 中其它 kernel、分支或 CPU/PIM 交织 trace。PIM 数据服务为固定可配置计算黑盒，128B 返回带宽理想化；本次只修地址翻译调度，不声称精确 Xeon 6 MMU 或 AiM 实测时序。Stage 3.5 的 cache/DRAM 用于 PTE 与普通 CPU 结果数据共享，PIM 矩阵/向量数据未进入 CPU cache。

```bash
cd /home/xfy/projects/pim-gemv-stack
bash scripts/run_stage35.sh /home/xfy/projects/ChampSim-pim-stage3 /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux
bash scripts/run_stage4.sh /home/xfy/projects/ChampSim-pim-stage3 /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux
```

完整配置、源码指纹、所有 case 和命令在两个新目录的 `results.json`；逐指令/逐地址 audit 在服务器的 `artifacts/stage35-multi-address-server` 与 `artifacts/stage4-multi-address-server`。
