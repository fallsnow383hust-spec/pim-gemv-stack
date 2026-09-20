# Stage 5：单核单线程 CPU+PIM 混合 Trace 进展

最后更新：2026-09-18（Asia/Shanghai）

## 本阶段边界

Stage 5 首先固定为一个进程、一个应用线程、一个固定物理核。目标是让真实程序 ROI 中的普通 CPU 指令与 PIM 宏指令处于同一程序顺序；CPU 参考 GEMV 只负责验证数值，不得同时进入 trace。多线程、多核和多 PIM engine 不在 5.1 中混入。

本阶段不宣称精确建模 Xeon 6，也不使用该措辞。4 KiB 的 PA 是确定性 replay 映射，不是从服务器 `/proc/pagemap` 测得的物理放置。

## 分步状态

| 子阶段 | 内容 | 状态 | 验收证据 |
|---|---|---|---|
| 5.1a | marker ABI、Pin 过滤、上游 64B CPU trace + JSONL sidecar | 服务器验收通过 | Pin 4.4 编译通过；begin/end 均位于 CPU index 1300，参考实现无泄漏 |
| 5.1b | sidecar + CPU trace 归一化为 `pim-mixed-trace-v9` | 服务器验收通过 | 流式双遍正规化；650 万事件仅使用 188,404 KiB 峰值内存；单调 `event_seq` 与 CPU/PIM 插入顺序通过 |
| 5.1c | reference workload 端到端 smoke | 服务器验收通过 | 固定 core 0；数值检查通过；CPU、PIM 与 support 指令同时存在 |
| 5.2 | 真实 LLM 前端（单 token decode） | **第一阶段服务器验收通过** | llama.cpp + SmolLM2-135M BF16；211 个真实 GEMV；严格 1C1T；完整 3.99 GB v9 trace 已生成 |
| 5.3 | ChampSim 流式读取 v9 混合 trace 并重做翻译瓶颈分析 | **服务器验收通过** | 6 个同 trace case；CPU/PIM 分源 DTLB/STLB、PTW queue/walker、PTE cache/DRAM 与 PIM 最慢子地址均有独立计数 |

## 关键契约

1. marker 使用无副作用的 `xchg bx,bx` 魔术指令；命令与 payload 分别经 `r15/r14` 传递。魔术指令本身不进入 CPU trace。
2. `PIM_GEMV_BEGIN` 到对应 `PIM_GEMV_END` 之间的 CPU reference GEMV 指令全部过滤。两端记录的 `cpu_instruction_index` 必须相同，否则归一化器拒绝 trace。
3. 编译器可见的 PIM 地址操作数保持在 `r8/r9/r10`，结果地址保持在 `r11`；PIM 仍使用既有双 ZMM FP32 累加语义。
4. 单应用线程、固定核是输入合法性条件。发现其他应用线程活动或 marker 间迁核时，trace 必须验收失败。
5. 普通 CPU 指令沿用 ChampSim `input_instr` 的 PC、分支、最多 4 个源寄存器、2 个目的寄存器、4 个读地址和 2 个写地址。PIM 一条宏指令仍只占一个 ROB entry，但内部派生多地址翻译。

## 服务器环境盘点

- 服务器：Intel Xeon 6 主机，SSH `xfy@100.101.227.27`。
- 现有：`perf`、`taskset`、`numactl`、GCC 15、Python 3.14。
- 已安装外部依赖：Intel Pin 4.4 与 llama.cpp；工具和模型均不提交 Git。
- 真实前端：llama.cpp 固定到 commit `930e2fa5995789efbf249a8bf61325bb626e417b`。
- 真实模型：`SmolLM2-135M-BF16.gguf`，259 MB，SHA-256 为 `9d00c56fe60a70659db0d905dfec6b95ea52b8d5f3f8c9b1229448b04402e6bf`。
- 选择：使用 Intel 官方 Pin 4.4 工具包；它是 x86-64 用户态动态二进制插桩工具。工具包作为外部依赖放在服务器项目依赖目录，不提交 Git。

## 2026-09-16 服务器验收结果

- Intel Pin：`pin-4.4-99977-54fbb8814`。
- 官方压缩包 SHA-256：`3138183a5d2b51ea5c8f29edd148b67ac9c249e2c510cc0e9e2a5880f523a34c`。
- reference workload：`M=37, K=65, LDM=64, beta=0, accumulator_pairs=4`，BF16 输入/输出、FP32 reference 累加；输出数值检查通过。
- 固核：服务器允许列表解析后使用 core 0；`single_thread_violations=0`，`core_migrations=0`。
- 普通 CPU trace：2,594 条 `input_instr`，166,016 bytes，严格等于 `2594 × 64`。
- 被过滤的 CPU reference GEMV：15,246 条动态指令。
- 插入的 PIM 序列：6 条 `PIM_OP`，另有 12 条 ZMM 初始化/转换/写回 `CPU_OP`；混合 ROI 共 2,612 条架构指令。
- marker 边界：`PIM_GEMV_BEGIN.cpu_instruction_index = PIM_GEMV_END.cpu_instruction_index = 1300`。该相等性直接证明 reference 区间没有 CPU 指令写入 trace。
- 映射：6 个唯一 4 KiB replay 页面；这是 trace 构造模型，不代表服务器真实 PA。
- trace 顺序：普通 CPU 指令在 PIM 序列前后均存在；PIM 不是追加在文件末尾。第一个 PIM 宏指令位于全局 `event_seq=1306`。
- 反汇编：四个 marker 都是 `66 87 db`（`xchg bx,bx`），tracer 单独识别且不写入 CPU trace。

小型结构化结果写入 `reports/stage5-1c1t-smoke/results.json`；大体积 `cpu.trace` 与 `mixed.jsonl` 只保存在忽略的 `artifacts/stage5-1c1t-smoke/`。

## 2026-09-16 真实 LLM 第一阶段验收

### 为什么换掉 `llama-cli`

首轮 `llama-cli -t 1 -tb 1` 虽然只有一个计算 worker，却在 ROI 内留下
337,231 条非 owner 应用线程指令。它们来自 CLI 控制/UI 与计算线程并存，
因此该 trace 被严格验收器拒绝，不能通过“悄悄过滤”冒充单线程结果。

正式 baseline 改用 llama.cpp 官方同步 `llama-simple`：在 context 中显式设置
`n_threads=1` 和 `n_threads_batch=1`，并用 `taskset -c 0` 固定进程。第二轮结果
只有 Pin thread 0，`single_thread_violations=0`，`core_migrations=0`。这说明
当前 5.2 是严格的 1 core / 1 application compute thread，而不是笼统地把
`-t 1` 当作证明。

### 工作负载与 lowering

- prompt：`The capital of France is`；生成 2 token；ROI 选择第一条单 token decode。
- 权重与向量输入：BF16；FP32 累加；llama.cpp 目的 tensor 为 FP32，因此本轮
  使用 FP32 结果存储策略。没有把真实 FP32 结果伪装成 BF16。
- 标记到 211 个满足契约的 dense GEMV。CPU reference kernel 仍真实执行以保证
  模型输出正确，但其 29,874,864 条动态指令由 Pin 过滤并在相同程序位置替换为
  PIM lowering。
- 真实 shape 分布：`(M,K,LDM)=(576,192,576)` 60 次、`(576,576,576)`
  60 次、`(576,1536,576)` 60 次、`(1536,576,1536)` 30 次、
  `(576,49152,576)` 1 次。

### 正式产物

服务器目录：`artifacts/stage5-llm-smollm2-simple-1c1t/`。

| 产物 | 大小 | SHA-256 / 含义 |
|---|---:|---|
| `cpu.trace` | 416,035,264 B | `74288eeb1923ebd31a9d32b7eed1160de991299aa7dccaf68ef5cf1f0e770c6f`；6,500,551 条 64B CPU 记录 |
| `markers.jsonl` | 81,109 B | `0ce99c9956154f29ddaa8c0c8f2b52db9c3b0511111b7cd62fea585aeedc14e7`；211 对 GEMV marker |
| `mixed.jsonl` | 3,990,211,226 B | `553db5719e54831d76c16ab247f1ddca4c287f202f4af953ac144418b1b14de5`；完整 v9 混合 trace |

正规化结果共有 6,657,463 条架构事件：6,500,551 条普通 CPU 指令、
131,328 条 PIM 宏指令和 25,584 条 ZMM 初始化/FP32 写回 support 指令；加上
header 与 VM map 共 6,657,465 行。4 KiB replay 映射覆盖 66,661 页。流式双遍
正规化耗时 2:15.44，峰值 RSS 188,404 KiB；`--scan-only` 完整扫描耗时
48.42 秒，峰值 RSS 165,300 KiB。

可复现集成位于 `integrations/llama_cpp/`，运行入口为
`scripts/run_stage5_llama_trace.sh`。补丁固定到上述 llama.cpp commit，避免依赖
服务器上未记录的手工源码状态。

## 2026-09-17 Stage 5.3 翻译瓶颈验收

ChampSim runner 现在逐行读取完整 v9 trace；summary 模式不保留 665 万条逐指令
audit。真实 demand-only 基线退休 6,657,463 个事件，耗时 24,806,885 cycles、
IPC 0.26837；7,937,889 次翻译请求与响应逐项守恒。一次完整回放峰值 RSS
158,428 KiB，没有按 3.99 GB JSONL 大小增长。

- CPU 共 3,604,065 个子地址翻译，DTLB miss rate 0.562%；PIM 共 4,333,824 个，
  DTLB miss rate 37.401%。进入 STLB 的 CPU/PIM 请求中，miss rate 分别为
  31.539% 与 82.177%。
- 69,014 个 demand walk 的 PTW admission/queue wait 均为 0；4 个 walker 的
  `walker_saturated_cycles=1,081,587`，但 `walker_blocked_cycles=0`。因此本基线
  不能把 PTW queue 等待写成瓶颈，walker 全忙与真正阻塞也必须分开。
- 20,916 个物理 PTE cache-line 请求的延迟 avg/p50/p95/max 为
  59.49/5/133/314 cycles；MMU 的 PTE 延迟和与共享层次逐项相等。
- 每条 PIM 指令恰有一个最后返回的关键子地址：matrix 68,241 次、vector
  63,087 次；其 path 为 L1 62,518、STLB 21,414、walk 47,396。最慢地址单独
  晚于次慢地址的尾部 p50/p95/max 为 0/7/1,583 cycles。

正式结果还包括 perfect-L1、33-wide DTLB、64K-entry STLB、扩展 PTW/walker
及 1-cycle PTE 后端五个反事实。它们会改变乱序重叠、合并和 cache 状态，
`cycles_removed` 不能相加。完整数字与配置见
`reports/STAGE5_3_TRANSLATION_BOTTLENECK.md` 和
`reports/stage5-translation-bottleneck/results.json`；复现入口为
`scripts/run_stage53_translation_bottleneck.sh`。

2026-09-18 已将两个经验证仓库同步到 GitHub 的
`codex/stage5-translation-bottleneck` 分支：软件栈仓库为 `15484ae`，
ChampSim 仓库为 `f8971f7d`。大体积 trace、build 目录和运行日志仍仅保留在
服务器，未提交 Git。

## 2026-09-20 Stage 5.4 PC-stride 翻译预取验收

在同一条 3.99 GB SmolLM2 trace 和完全相同的 1C1T/OoO/PIM/MMU/cache/DRAM
配置上，只扫描 PC+ASID stride lookahead distance `1/2/4/8`。当前 PIM 指令
已经显式给出的 sibling VPN 会被抑制，不能冒充预测命中。逐 ticket 审计把地址
有用率 `(timely+late)/issued` 与及时率 `timely/(timely+late)` 分开，并记录
candidate 排队、timely lead、late remaining、PTE/cache/DRAM 和共享资源副作用。

- `d1/d2/d4/d8` 的地址有用率分别为 58.34%/47.33%/28.62%/28.38%，及时率
  分别为 35.83%/47.33%/80.42%/82.32%。更远 lookahead 主要把 late 转为
  timely，但冗余率在 d8 达 71.08%。
- d8 cycles 最低（24,681,716，speedup 1.0051×），demand walk 减少 18.99%，
  但总 walk 为 baseline 的 1.002×、PTE 64B line 为 1.134×，DRAM read 只增加
  17。PTW queue/walker blocked 均未增加，CPU data miss 仅 L1 增加 30。
- d4 比 d8 只多 415 cycles，却只发射约 54% 的预取且 DRAM 增量更小，因此它是
  更合适的性能/成本 Pareto 点。d8 的 32-entry candidate queue 已满，p50/p95
  排队 317/813 cycles，继续扩大 distance 不合理。
- eager adjacent-PTE 对照只获得 1.0003×，虽然 PTE line 降至 0.831×，但
  unused/evicted 达 67.52%。这为实现论文 SBFP 的 distance 学习和节流提供了
  直接动机，不能把 eager adjacent 当作 SBFP。

完整结果见 `reports/STAGE5_4_STRIDE_PREFETCH.md` 和
`reports/stage5-stride-prefetch/results.json`；复现入口为
`scripts/run_stage54_stride_prefetch.sh`。

## 当前不能声称的结论

- 当前 whole-GEMV marker 会在该动态程序点展开 PIM/ZMM compute slice；每条 PIM
  之间的动态 GPR 地址更新以及 mask/config setup 尚未成为真实 CPU 指令。报告中
  已在 header 的 `omitted_pim_support` 明示，不能在 ChampSim 阶段忘记这项边界。
- 目前只完成简单 PC-stride 与 demand-only eager adjacent 对照；还没有实现或
  声称复现 ATP/SBFP，也没有把 ISCA'21 在筛选 workload 上的 speedup 搬到这里。
- 当前只有受控 1C1T baseline；它不能代表生产环境多线程、多核或多请求 serving。

## 下一验收动作

1. 按 `NoFP → eager adjacent → full NaiveFP → SBFP` 隔离 free-PTE locality，
   再实现 STP/H2P/MASP、Fake PQ 与 enable/select counter 组成 ATP；比较
   PC-stride、ATP、PC-stride+SBFP、ATP+SBFP。
2. 简单预取与 ATP/SBFP 在 1C1T 稳定后，再分别扩展 SMT、同核多软件线程、多核和多请求，
   每次只改变一个并发维度。
