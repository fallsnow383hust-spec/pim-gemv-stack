# Stage 5.7：当前 PIM 指令页面过滤开关对照

状态：**passed**；运行节点：`server-MW54-HP0-000`。

同一条真实 SmolLM2 CPU/PIM 混合 trace、同一二进制和所有时序参数，比较五组预取器的过滤开关。
`filter_on` 保留旧规则：当前 PIM 指令地址列表中的页在真实 PQ、ATP Fake PQ 和 SBFP sampler 输入前被抑制。
`filter_off` 只解除这项规则；近期候选去重、MMU 正常查找/合并、队列预算与仲裁保持不变。
知道页面将被访问并不代表翻译已完成；本实验允许这些页面竞争提前翻译机会，同时测量资源代价。
正式基线无翻译预取，全部 case 的 adjacent eager installs 均须为零。

## 开关的成对影响

所有 Δ 为 off−on；speedup=on cycles/off cycles，超过 1 表示关闭过滤更快。

| 预取器 | off/on speedup | 程序 cycles Δ | PIM 地址平均延迟 Δ | PIM 全部翻译 avg Δ | PIM ISA 完成 avg Δ | demand/prefetch walk Δ | PTE 请求 Δ | DRAM 读 Δ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| atp_cold | 1.001461× | -36,183 | -23.47 | -28.82 | -8.04 | -6,713/+8,915 | +6,721 | +101 |
| sbfp | 1.000824× | -20,416 | -2.59 | -4.77 | -4.56 | -14,187/+0 | -4,289 | +0 |
| atp_sbfp_cold | 1.000708× | -17,523 | -3.14 | -3.92 | -3.59 | -1,196/+4,004 | +3,054 | +85 |
| atp_sbfp_mid | 1.000896× | -22,183 | -4.45 | -5.44 | -4.63 | -1,402/+4,261 | +3,132 | +85 |
| pc_stride_d4 | 0.997367× | +65,171 | +11.96 | +17.23 | +14.95 | +66/-49 | -928 | +0 |

## PIM ISA 翻译与完成延迟

延迟单位为 cycles；STLB miss rate 的分母是实际 STLB 访问，PB 位于 STLB 之后。

| case | cycles | vs 无预取 | DTLB/STLB miss | PB hits | 单地址 avg | 全部翻译 avg/p95 | 最慢独占尾部 avg/p95 | ISA 地址就绪→完成 avg/p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 24,802,314 | 1.000000× | 36.88%/83.28% | 0 | 115.17 | 186.56/721 | 4.68/5 | 517.88/1329 |
| atp_cold_filter_on | 24,802,314 | 1.000000× | 36.85%/83.27% | 216 | 115.16 | 186.55/721 | 4.66/5 | 517.79/1329 |
| atp_cold_filter_off | 24,766,131 | 1.001461× | 33.20%/82.06% | 32,302 | 91.69 | 157.73/659 | 4.56/5 | 509.75/1329 |
| sbfp_filter_on | 24,788,857 | 1.000543× | 36.59%/83.18% | 297,732 | 112.20 | 183.25/707 | 4.80/5 | 514.77/1331 |
| sbfp_filter_off | 24,768,441 | 1.001368× | 36.45%/83.47% | 605,143 | 109.61 | 178.48/690 | 4.61/5 | 510.21/1329 |
| atp_sbfp_cold_filter_on | 24,765,716 | 1.001478× | 34.97%/82.69% | 275,725 | 102.69 | 171.21/660 | 4.60/5 | 509.96/1329 |
| atp_sbfp_cold_filter_off | 24,748,193 | 1.002187× | 34.23%/82.60% | 260,156 | 99.55 | 167.29/650 | 4.65/5 | 506.37/1329 |
| atp_sbfp_mid_filter_on | 24,770,159 | 1.001298× | 35.06%/82.80% | 277,333 | 103.40 | 172.13/662 | 4.71/5 | 510.64/1329 |
| atp_sbfp_mid_filter_off | 24,747,976 | 1.002196× | 34.15%/82.57% | 258,505 | 98.95 | 166.69/648 | 4.59/5 | 506.01/1329 |
| pc_stride_d4_filter_on | 24,682,131 | 1.004869× | 33.24%/82.35% | 21,082 | 88.73 | 152.34/627 | 3.90/5 | 490.36/1329 |
| pc_stride_d4_filter_off | 24,747,302 | 1.002223× | 33.61%/82.41% | 21,580 | 100.69 | 169.57/657 | 4.57/5 | 505.32/1329 |

## 有用、及时和当前指令页面

有用率=(timely+late)/issued，及时率=timely/(timely+late)，及时且有用比例=timely/issued。
这些是翻译预取使用率，并非未来某次 matrix 完整基地址的预测准确率。

| case | PIM-trigger issued | 有用率 | 及时率 | 及时且有用 | 当前指令页 issued | 该类有用率/及时率 | 同条 PIM 首次使用 timely/late |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 0 | N/A | N/A | N/A | 0 | N/A/N/A | 0/0 |
| atp_cold_filter_on | 70 | 44.29% | 93.55% | 41.43% | 0 | N/A/N/A | 0/0 |
| atp_cold_filter_off | 66,131 | 9.24% | 85.76% | 7.93% | 51,069 | 0.11%/0.00% | 0/0 |
| sbfp_filter_on | 20,597 | 86.54% | 100.00% | 86.54% | 0 | N/A/N/A | 0/0 |
| sbfp_filter_off | 34,214 | 94.37% | 100.00% | 94.37% | 21,006 | 92.52%/100.00% | 19,429/0 |
| atp_sbfp_cold_filter_on | 28,073 | 68.80% | 99.27% | 68.30% | 0 | N/A/N/A | 0/0 |
| atp_sbfp_cold_filter_off | 66,932 | 30.21% | 98.99% | 29.90% | 43,319 | 11.58%/98.92% | 4,964/0 |
| atp_sbfp_mid_filter_on | 27,165 | 70.50% | 99.27% | 69.99% | 0 | N/A/N/A | 0/0 |
| atp_sbfp_mid_filter_off | 66,991 | 30.12% | 98.99% | 29.82% | 43,312 | 11.56%/98.86% | 4,951/0 |
| pc_stride_d4_filter_on | 27,324 | 33.33% | 70.78% | 23.59% | 0 | N/A/N/A | 0/0 |
| pc_stride_d4_filter_off | 82,296 | 8.04% | 96.10% | 7.73% | 51,518 | 0.10%/0.00% | 0/14 |

`pim_known_instruction_page` 表示生成预取时，目标页属于触发 PIM 指令的地址集合；
它不证明预取由同一条 PIM 使用。`useful_by_consumer.same_pim_instruction` 才跟踪实际首次使用者。
多个等待需求合并时，同条 PIM、其他 PIM、CPU 类别可以重叠，不能相加作为互斥总数。
consumer 计数限于 ticket 首次被需求使用的完成组，不包含以后所有缓存重用。footprint 分类统计已发出 ticket，
不覆盖所有原始候选；known_demand_duplicate 累加真实候选和 SBFP 邻居的重复拒绝事件（含 CPU/PIM），
不包含 ATP Fake PQ 拒绝，不是唯一页数或所有训练入口的拒绝总数；off 下仍可能保留 CPU 拒绝。
取消过滤也改变 Fake PQ/sampler 学习，因此成对差异包含学习反馈，不只是新增当前页请求的直接收益。

timely 的操作定义是需求在 PB 查找完成时有效命中，不保证翻译在需求最初提交前已经准备好；lead 包含 PB 查找延迟。
late 表示需求合并到 prefetch-led walk；late remaining 从合并时刻起计，不包含合并前等待。
SBFP 只填充 PB，不能救回已经确定 PB miss 或已开始 walk 的需求；它自身不发 walk，late 结构上为零，
因此 SBFP 的 100% 条件及时率不能解释成全部需求都提前准备完毕。

## 页表与共享资源开销

| case | demand/prefetch walks | PTE 请求 | DRAM 读 Δ | PTW admission avg/p95 | PTWQ avg/p95 | walker service avg/p95 | PTE latency avg/p95 | walker 饱和 cycles | queue drop |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 69,167/0 | 20,975 | +0 | 0.00/0 | 0.00/0 | 68.60/140 | 59.34/133 | 1,085,056 | 0 |
| atp_cold_filter_on | 69,017/224 | 21,022 | +10 | 0.00/0 | 0.00/0 | 68.63/143 | 59.32/133 | 1,086,823 | 0 |
| atp_cold_filter_off | 62,304/9,139 | 27,743 | +111 | 0.00/0 | 0.00/0 | 60.71/135 | 46.80/133 | 944,034 | 0 |
| sbfp_filter_on | 50,344/0 | 15,941 | +0 | 0.00/0 | 0.00/0 | 91.46/162 | 76.34/133 | 1,060,303 | 0 |
| sbfp_filter_off | 36,157/0 | 11,652 | +0 | 0.00/0 | 0.00/0 | 124.72/165 | 102.44/163 | 1,053,250 | 0 |
| atp_sbfp_cold_filter_on | 48,771/2,853 | 17,605 | +26 | 0.00/0 | 0.00/0 | 86.66/162 | 69.95/135 | 1,006,954 | 0 |
| atp_sbfp_cold_filter_off | 47,575/6,857 | 20,659 | +111 | 0.00/0 | 0.00/0 | 83.47/162 | 61.07/133 | 1,003,116 | 0 |
| atp_sbfp_mid_filter_on | 48,870/2,927 | 17,646 | +27 | 0.00/0 | 0.00/0 | 86.68/162 | 69.84/135 | 1,012,478 | 0 |
| atp_sbfp_mid_filter_off | 47,468/7,188 | 20,778 | +112 | 0.00/0 | 0.00/0 | 83.10/162 | 60.79/133 | 1,002,447 | 0 |
| pc_stride_d4_filter_on | 62,324/6,845 | 23,970 | +8 | 0.00/0 | 0.00/0 | 63.78/140 | 52.64/133 | 980,889 | 0 |
| pc_stride_d4_filter_off | 62,390/6,796 | 23,042 | +8 | 0.00/0 | 0.00/0 | 67.53/141 | 54.58/133 | 1,043,142 | 181,488 |

共享资源为 CPU/PIM 合计。results.json 另外保留 CPU 数据 L1D/L2/LLC miss 变化、MSHR/PTWQ full、
walker blocked、队列深度、预取等待/提前量、ATP enable/select/FPQ 状态和 SBFP FDT/sampler 状态。
平均剩余 walk/PTE 延迟上升可能来自便宜样本被消除，需要同时看总请求量和等待。

## 初始化敏感性与解释边界

- filter on：cold/mid cycles=24,765,716/24,770,159；PIM 全部翻译 avg=171.21/172.13。
- filter off：cold/mid cycles=24,748,193/24,747,976；PIM 全部翻译 avg=167.29/166.69。

cold 为 ATP counter 0/0/0，mid 为 128/32/2；两者都保留，避免只展示有利初值。
所有 filter-on case 和无预取基线必须复现 Stage 5.5 cycles。source 分类旧统计累加错误已修正，
它不改变时序；旧报告按 source 的计数不能直接作为新分类计数的基准。
当前指标不能证明严格的全程序关键路径因果贡献；PIM 平均翻译变快也不保证整程序同比加速。
本实验固定 PACC=4 trace、PIM latency=32、II=1、engine=1；后端参数是研究假设。
尚未引入 PC+operand-role 完整矩阵基地址预测，这一开关对照先隔离旧预取器的适配影响。

## 可复现性

trace SHA256：`553db5719e54831d76c16ab247f1ddca4c287f202f4af953ac144418b1b14de5`；每 case 6,657,463 events、131,328 PIM ISA。
源码 SHA256：`2e13a509b7a39b98bc683da733c497c98820c3268121720041603e8b7346153c`；release binary SHA256：`ff18c101a1429c3825a0be45bb1580c95003568d186f422c7501811aabfc858e`。
Release、ASan/UBSan、独立 MMU 和 Python regression 均通过；结果验证事件/响应/PTE/预取分类守恒和成对配置一致。
续跑只复用 fingerprint 与 audit SHA 完全一致的已验证 case；fingerprint 包含源码、配置、trace、ChampSim 和二进制。
复现：`STAGE57_WORKERS=6 bash scripts/run_stage57_pim_sibling_filter.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。
续跑增加 `STAGE57_RESUME=1`。完整结果：`reports/stage5-pim-sibling-filter/results.json`。
