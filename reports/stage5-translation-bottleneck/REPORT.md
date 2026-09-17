# Stage 5.3：真实 SmolLM2 混合 Trace 的地址翻译瓶颈

状态：**passed**；运行节点：`server-MW54-HP0-000`。

本阶段对 Stage 5.1/5.2 生成的单核单线程 `pim-mixed-trace-v9` 逐行回放；
共退休 6,657,463 个事件，其中 CPU 6,526,135、PIM 131,328。
3.99 GB JSONL 不会整体载入内存。所有 PIM 指令保留其全部矩阵列与向量子地址，并单独记录最后返回的关键子地址。

## 基线分层结果

- CPU：DTLB miss rate 0.562%，STLB miss rate 31.539%；PIM：DTLB miss rate 37.401%，STLB miss rate 82.177%。
- PTW：demand walk 69,014；admission wait p50/p95/max = 0/0/0 cycles；
  queue wait p50/p95/max = 0/0/0 cycles。
- walker：peak 4，busy/saturated/blocked = 1,315,848/1,081,587/0 cycles；
  walk service p50/p95/max = 7/140/594 cycles。
- PTE 层次：20,916 个 64B 请求；延迟 avg/p50/p95/max = 59.49/5/133/314 cycles；
  L1D/L2/LLC translation miss = 9,738/8,522/8,505，
  DRAM read row hit/miss = 2,303/38,230。
- PIM 最慢子地址：matrix/vector = 68,241/63,087；path = `{"l1": 62518, "stlb": 21414, "walk": 47396}`；
  submission wait p50/p95/max = 13/35/263 cycles，
  service p50/p95/max = 46/675/2478 cycles，
  单独慢于次慢地址的尾部 p50/p95/max = 0/7/1583 cycles。

## 归因结论

- **PTW Queue 不是瓶颈**：基线 admission/queue wait 的 p50、p95、max 全为 0，peak queue 为 0。
- **walker 有饱和现象，但不是关键路径主因**：基线 saturated 1,081,587 cycles、blocked 0 cycles；
  `wide_ptw` 将 saturated 降到 0 cycles 后，整程序 speedup 仍只有 0.0110%。
- **DTLB 提交扇出主要缩短 PIM 局部等待**：`wide_dtlb` 把 PIM 全地址翻译均值从 189.52 降到 183.17 cycles，
  但整程序 speedup 只有 0.0184%；最慢子地址相对次慢地址的 p95 尾部只有 7 cycles，说明常见 join 尾部短、少数 max=1583 的离群点不会主导总周期。
- **STLB 容量不是主因**：`large_stlb` 仅减少 2,045 次 walk（2.96%），整程序 speedup 0.0184%。
- **PTE cache/DRAM 服务是翻译子系统内的主导杠杆**：`ideal_pte` 移除 504,329 cycles，达到 `perfect_l1` 移除周期的 94.63%；
  但 `perfect_l1` 的整程序 speedup 上限也只有 2.196%，说明其余执行、CPU 数据层次与乱序重叠仍占绝大部分。该 94.63% 只比较两个反事实边界，不是可相加的周期分解。

## 因果对照（不可相加）

| case | cycles | 对基线 speedup | demand walks | PIM 全地址翻译平均周期 |
|---|---:|---:|---:|---:|
| baseline | 24806885 | 1.0000× | 69014 | 189.52 |
| perfect_l1 | 24273942 | 1.0220× | 0 | 59.69 |
| wide_dtlb | 24802314 | 1.0002× | 69038 | 183.17 |
| large_stlb | 24802314 | 1.0002× | 66969 | 189.86 |
| wide_ptw | 24804163 | 1.0001× | 69013 | 189.19 |
| ideal_pte | 24302556 | 1.0208× | 68554 | 62.37 |

- `perfect_l1` 保留原 DTLB 提交宽度，只把每个翻译变成 1-cycle L1 命中；用于界定 DTLB miss 及其以下路径的总上限。
- `wide_dtlb` 只把 L1 DTLB 提交宽度提高到 33；用于识别 PIM 多子地址串行注入造成的阻塞。
- `large_stlb` 只扩大 STLB；用于识别 STLB 容量 miss，而不消除其查找延迟。
- `wide_ptw` 同时扩展 PTW queue、STLB miss slots、walker、walk/fill ports；用于识别 PTW 排队与 walker 饱和这一组耦合资源。
- `ideal_pte` 保留 CPU 数据 cache/DRAM 流量，但把 PTE 后端改成 1-cycle、64-port/slot 固定后端；用于界定 PTE cache/DRAM 延迟及争用上限。
- 本轮最大单项 speedup 是 `perfect_l1` 的 1.0220×。它是反事实上限，不等于可独立相加的周期占比。

这些对照会改变乱序重叠、请求合并和后续 cache 状态，所以各 case 的 `cycles_removed` 严禁相加。
绝对事件、等待分布、CPU/PIM 分源计数和每个 case 的完整摘要均在 `reports/stage5-translation-bottleneck/results.json`。

## 验证与边界

- Release 与 ASan/UBSan 各通过 29 项原生契约测试；Python 回归通过。
- 每个全量 case 均核对 6,657,463 个退休事件、131,328 个 PIM 事件、翻译请求/响应守恒、CPU 数据响应守恒；共享 PTE case 还核对 MMU↔L1D↔层次请求守恒。
- CPU/PIM DTLB、STLB 比率按逻辑子请求的最终返回路径计数；同页在途合并仍是独立逻辑请求，物理 walk/PTE 流量另由 MMU 与层次计数，不把两种口径混用。
- 普通 CPU memory operand 来自 ChampSim 64B input_instr；该格式没有访问字节数和地址源寄存器，因此每个非零地址按 1B 访问计时。
- 取指为理想 1-cycle，无 ITLB；PIM 矩阵/向量的数据服务不进入 CPU cache，只有其地址翻译进入共享 MMU。
- v9 的 branch direction 与 taken target 被保留，但隔离 harness 没有实例化 branch predictor/BTB 模块；绝对 IPC 包含核心的 empty-module 默认行为。所有翻译反事实使用同一设置。
- 参数是明确的研究模型，不是对 Xeon 6 结构或延迟的自动探测。回放 PA 是 Stage 5 的确定性 4KB 映射，不是实测物理映射。
- 插入的 PIM/ZMM compute slice 仍沿用 Stage 5.1 的已知限制：不包含所有动态 GPR 更新及 mask/config 指令。

复现：`bash scripts/run_stage53_translation_bottleneck.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。
