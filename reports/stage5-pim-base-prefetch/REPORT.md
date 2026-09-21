# Stage 5.6：PC + matrix operand role 的矩阵基址翻译预取

状态：**passed**；运行节点：`server-MW54-HP0-000`。

本阶段继续使用与 Stage 5.3–5.5 相同的真实 SmolLM2 1C1T CPU/PIM 混合 trace。正式基线为 No prefetch；
`adjacent_pte`/eager free-PTE 安装被排除。预测器以 `(ASID, PC, matrix-role)` 为键，每条动态 PIM ISA
只输入一个矩阵基址 4KB VPN；矩阵列子地址、vector operand 和普通 CPU 访存均不参与训练。

## 这轮测量的边界

这轮只评价矩阵**基址页**预测。即使基址预测正确，本轮也不读取 tile shape/stride/layout 去展开其余矩阵页；
因此结果是后续 layout-aware tile expansion 的干净前置实验，不代表完整 tile 预取器的最终覆盖率或流量。
地址准确率按预测指定的未来第 `distance` 次动态 `(PC, matrix-role)` 出现来核对，而不是看该页以后是否被任意访存碰巧使用。

## 基址预测：是否准确、是否及时

| case | base observations | raw (coverage) | admitted / sibling-rejected | evaluated / unresolved | correct / wrong | address accuracy | timely / late | semantic timeliness |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| matrix_base_d1 | 131,328 | 112,482 (85.65%) | 0 / 112,482 | 112,478 / 4 | 103,086 / 9,392 | 91.65% | 0 / 103,086 | 0.00% |
| matrix_base_d2 | 131,328 | 112,482 (85.65%) | 0 / 112,482 | 112,474 / 8 | 94,266 / 18,208 | 83.81% | 0 / 94,266 | 0.00% |
| matrix_base_d4 | 131,328 | 112,482 (85.65%) | 0 / 112,482 | 112,466 / 16 | 76,626 / 35,840 | 68.13% | 0 / 76,626 | 0.00% |
| matrix_base_d8 | 131,328 | 112,482 (85.65%) | 0 / 112,482 | 112,458 / 24 | 47,826 / 64,632 | 42.53% | 0 / 47,826 | 0.00% |

`raw` 是预测器本身产生的基址预测；`admitted` 是通过 sibling/recent/queue 过滤、实际进入有限预取队列的数量。
地址准确率为 `correct/evaluated`；语义及时率为 `timely/correct`，其中只有在目标基址到达前翻译已 ready 才算 timely。
未进入队列或目标到达时仍未完成的正确预测都不能算 timely。trace 尾部尚未到达目标 occurrence 的预测单列为 unresolved。

四个 distance 的每一个原始预测都被 `known_demand_duplicate` 命中：预测的未来 base VPN 已经属于当前 PIM ISA 由 matrix 配置展开出的 tile VPN 集合。它不是队列太小，也不是 walker 来不及；在禁止当前指令 sibling 冒充未来预取收益的审计规则下，这些预测没有新增翻译覆盖，所以全部不入队。
预测器经过两个相同 stride 才产生预测，因此四组 raw coverage 都是 85.65%。
但 lookahead 从 d1 增至 d8 时，地址准确率从 91.65% 降至 42.53%：更远目标更容易跨越 tile/phase 边界，说明该 PC+role stream 的 stride 只在较短动态窗口稳定。

## 矩阵基址的真实翻译路径

| case | cycles | speedup | base DTLB miss | base STLB miss | base PB hit | base service avg/p50/p95 |
|---|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 24,802,314 | 1.00000× | 30.29% | 81.16% | 0 | 85.91 / 2 / 470 |
| flattened_pc_stride_d4 | 24,682,131 | 1.00487× | 27.53% | 80.13% | 32 | 62.47 / 2 / 383 |
| matrix_base_d1 | 24,802,314 | 1.00000× | 30.29% | 81.16% | 0 | 85.91 / 2 / 470 |
| matrix_base_d2 | 24,802,314 | 1.00000× | 30.29% | 81.16% | 0 | 85.91 / 2 / 470 |
| matrix_base_d4 | 24,802,314 | 1.00000× | 30.29% | 81.16% | 0 | 85.91 / 2 / 470 |
| matrix_base_d8 | 24,802,314 | 1.00000× | 30.29% | 81.16% | 0 | 85.91 / 2 / 470 |

这里每条 PIM ISA 恰好贡献一个 matrix-base request；base PB hit 是 STLB miss 后命中有限 prefetch buffer，
因此同时属于 STLB miss，不能再与 STLB hit 相加后重复解释。

## 传统 ticket 有用性、系统代价和 PIM ISA 影响

| case | issued | traditional useful/timely | demand/prefetch walks | total-walk amp. | PTE-line amp. | DRAM read Δ | queue drop | PIM all-trans avg Δ / ISA addr→complete avg Δ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| flattened_pc_stride_d4 | 28,439 | 32.50% / 71.21% | 62,324 / 6,845 | 1.000× | 1.143× | +8 | 0 | -34.22 / -27.52 |
| matrix_base_d1 | 0 | N/A / N/A | 69,167 / 0 | 1.000× | 1.000× | +0 | 0 | +0.00 / +0.00 |
| matrix_base_d2 | 0 | N/A / N/A | 69,167 / 0 | 1.000× | 1.000× | +0 | 0 | +0.00 / +0.00 |
| matrix_base_d4 | 0 | N/A / N/A | 69,167 / 0 | 1.000× | 1.000× | +0 | 0 | +0.00 / +0.00 |
| matrix_base_d8 | 0 | N/A / N/A | 69,167 / 0 | 1.000× | 1.000× | +0 | 0 | +0.00 / +0.00 |

传统 ticket 指标回答‘实际发出的翻译最终是否被任意 demand 使用’，语义基址指标回答‘预测的未来矩阵基址是否正确’；
二者刻意分开。副作用同时用额外 walk、PTE cache-line 请求、DRAM read、queue drop 和整条 PIM ISA 生命周期判断。

四个基址策略的 cycles 全部与 baseline 相同；若只按预测质量选点，`matrix_base_d1` 地址准确率最高：
speedup 1.00000×，
基址地址准确率 91.65%，语义及时率 0.00%，
PTE-line 流量 1.000×。
对照的 flattened `PC-stride d4` 为 1.00487×；它仍把同一 PIM PC 的所有矩阵列和 vector VPN
按提交次序混成一条 stride 流，所以只作为旧实现参照，不能用其 ticket 有用率冒充 matrix-base 预测准确率。

后续若进入 tile expansion，应在这组基址语义审计不变的前提下，使用 PIM 指令已有的 matrix base、
column stride、valid outputs 和 layout 生成 tile VPN 集合，并另外报告页集合 precision/recall、最慢子地址是否被覆盖，
以及扩展带来的 PTW/PTE/DRAM 放大；不能把基址准确率直接外推为整个 tile 的准确率。

PIM latency=32、II=1、engine=1 仍是研究模型假设，本阶段只改变地址翻译预测，不把该执行时间当成实测硬件参数。

机器可读结果：`reports/stage5-pim-base-prefetch/results.json`。
基址字节流、假想 tile 展开和关键子地址后续分析：`reports/STAGE5_6B_MATRIX_STREAM_ANALYSIS.md`。
复现：`bash scripts/run_stage56_pim_base_prefetch.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。
