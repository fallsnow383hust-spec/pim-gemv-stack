# Stage 5：单核单线程 CPU+PIM 混合 Trace 进展

最后更新：2026-09-16（Asia/Shanghai）

## 本阶段边界

Stage 5 首先固定为一个进程、一个应用线程、一个固定物理核。目标是让真实程序 ROI 中的普通 CPU 指令与 PIM 宏指令处于同一程序顺序；CPU 参考 GEMV 只负责验证数值，不得同时进入 trace。多线程、多核和多 PIM engine 不在 5.1 中混入。

本阶段不宣称精确建模 Xeon 6，也不使用该措辞。4 KiB 的 PA 是确定性 replay 映射，不是从服务器 `/proc/pagemap` 测得的物理放置。

## 分步状态

| 子阶段 | 内容 | 状态 | 验收证据 |
|---|---|---|---|
| 5.1a | marker ABI、Pin 过滤、上游 64B CPU trace + JSONL sidecar | 服务器验收通过 | Pin 4.4 编译通过；begin/end 均位于 CPU index 1300，参考实现无泄漏 |
| 5.1b | sidecar + CPU trace 归一化为 `pim-mixed-trace-v9` | 结构与过滤验收通过；尚非最终 timing trace | 3 项新增测试与 29 项全量 Python 回归通过；单调 `event_seq` 与 CPU/PIM 插入顺序通过 |
| 5.1c | reference workload 端到端 smoke | 服务器验收通过 | 固定 core 0；数值检查通过；CPU、PIM 与 support 指令同时存在 |
| 5.2 | 真实 LLM 前端（batch=1、单 token decode） | 未开始 | 服务器尚无 PyTorch/Transformers/llama.cpp 和模型；不能写成已完成 |
| 5.3 | ChampSim 读取 v9 混合 trace 并重做翻译瓶颈分析 | 未开始 | 不能使用 Stage 4 纯 compute-slice 结果冒充混合 workload 结果 |

## 关键契约

1. marker 使用无副作用的 `xchg bx,bx` 魔术指令；命令与 payload 分别经 `r15/r14` 传递。魔术指令本身不进入 CPU trace。
2. `PIM_GEMV_BEGIN` 到对应 `PIM_GEMV_END` 之间的 CPU reference GEMV 指令全部过滤。两端记录的 `cpu_instruction_index` 必须相同，否则归一化器拒绝 trace。
3. 编译器可见的 PIM 地址操作数保持在 `r8/r9/r10`，结果地址保持在 `r11`；PIM 仍使用既有双 ZMM FP32 累加语义。
4. 单应用线程、固定核是输入合法性条件。发现其他应用线程活动或 marker 间迁核时，trace 必须验收失败。
5. 普通 CPU 指令沿用 ChampSim `input_instr` 的 PC、分支、最多 4 个源寄存器、2 个目的寄存器、4 个读地址和 2 个写地址。PIM 一条宏指令仍只占一个 ROB entry，但内部派生多地址翻译。

## 服务器环境盘点

- 服务器：Intel Xeon 6 主机，SSH `xfy@100.101.227.27`。
- 现有：`perf`、`taskset`、`numactl`、GCC 15、Python 3.14。
- 缺失：系统中未发现 Intel Pin、DynamoRIO、PyTorch、Transformers、llama.cpp。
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

## 当前不能声称的结论

- 还没有真实 LLM CPU/PIM 混合 trace。
- 还没有 v9 trace 的 ChampSim 时序结果。
- 当前 whole-GEMV marker 会一次性插入 PIM/ZMM compute slice；每条 PIM 之间的动态 GPR 地址更新以及 mask/config setup 尚未成为真实 CPU 指令。因此当前 v9 smoke 用于验证过滤、交错和 schema，不能直接作为最终 timing trace。
- 还没有比较混合 workload 下 demand-only 与翻译预取器。
- 还不能判断真实 LLM 干扰使 TLB miss、PTW queue 或共享 cache/DRAM 中哪一项成为主导。

## 下一验收动作

1. 将已通过的 5.1 代码、报告和小型结果提交 Stage 5 分支并推送 GitHub。
2. 选择并固定真实 LLM 前端、模型、上下文长度和 token 数，再进入 5.2。
3. 在 LLM 前端中只标记满足 BF16 column-major 契约的 GEMV；不把其他 GEMM/量化 kernel 偷换成 PIM。
4. 完成 v9 ChampSim reader 后，才重做混合 workload 的翻译关键路径与预取比较。
