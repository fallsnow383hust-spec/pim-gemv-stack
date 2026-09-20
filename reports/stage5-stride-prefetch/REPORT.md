# Stage 5.4：真实 SmolLM2 混合 Trace 的 PC-stride 翻译预取

状态：**passed**；运行节点：`server-MW54-HP0-000`。

本阶段在 Stage 5.3 的同一条 1C1T SmolLM2 trace、相同 OoO/PIM/MMU/cache/DRAM 参数上，
只改变 translation prefetch policy 与 stride lookahead distance。预测器按 PC+ASID 观察已经被 MMU 接受的 demand VPN；
同一条多地址 PIM 指令已知的 sibling VPN 会被抑制，不能冒充预测命中。

## 指标定义

- 地址有用率（useful accuracy）：`(timely + late) / issued`；late 表示地址预测正确但需求到达时预取尚未完成。
- 严格准确率：`timely / issued`。及时率：`timely / (timely + late)`，把地址正确性与及时性分开。
- timely lead：预取填入 PB 到首次需求使用的提前周期；late remaining：需求合并后仍等待预取完成的周期。
- 副作用同时报告总 walk、PTE 物理行、DRAM read、冗余/未使用项和共享资源反压；不能只看 demand-walk reduction。

## 预测是否准确、是否及时

| case | issued | timely / late | 地址有用率 | 及时率 | CPU/PIM 分源有用率 | timely lead p50/p95 | late remaining p50/p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| pc_stride_d1 | 9,170 | 1,917 / 3,433 | 58.34% | 35.83% | 11.51% / 64.29% | 319 / 40943 | 146 / 176 |
| pc_stride_d2 | 15,600 | 3,495 / 3,889 | 47.33% | 47.33% | 12.36% / 49.90% | 316 / 70995 | 145 / 176 |
| pc_stride_d4 | 28,439 | 6,545 / 1,594 | 28.62% | 80.42% | 12.38% / 29.28% | 287 / 54462 | 93 / 147 |
| pc_stride_d8 | 52,683 | 12,309 / 2,644 | 28.38% | 82.32% | 11.97% / 28.74% | 324 / 11745 | 16 / 147 |

## 性能与副作用

| case | cycles | speedup | demand-walk reduction | total-walk amp. | PTE-line amp. | DRAM reads Δ | redundant / unused |
|---|---:|---:|---:|---:|---:|---:|---:|
| pc_stride_d1 | 24,692,163 | 1.0046× | 3.12% | 0.998× | 1.223× | +3 | 41.25% / 0.07% |
| pc_stride_d2 | 24,694,271 | 1.0046× | 5.49% | 0.997× | 1.226× | +5 | 52.24% / 0.08% |
| pc_stride_d4 | 24,682,131 | 1.0051× | 10.09% | 0.998× | 1.134× | +8 | 70.86% / 0.07% |
| pc_stride_d8 | 24,681,716 | 1.0051× | 18.99% | 1.002× | 1.134× | +17 | 71.08% / 0.07% |

| case | candidate wait p50/p95 / peak/drop | L1/STLB MSHR full Δ | PTWQ/walker blocked Δ | CPU data miss L1/L2/LLC Δ | PIM slowest-tail avg Δ | drain cycles |
|---|---:|---:|---:|---:|---:|---:|
| pc_stride_d1 | 1 / 1 / 4 / 0 | -137,909 / +0 | +0 / +0 | +10 / +0 / +0 | -1.37 | 0 |
| pc_stride_d2 | 1 / 424 / 8 / 0 | -111,262 / +0 | +0 / +0 | +13 / +0 / +0 | -1.31 | 0 |
| pc_stride_d4 | 182 / 643 / 16 / 0 | -120,316 / +0 | +0 / +0 | +27 / +0 / +0 | -1.10 | 0 |
| pc_stride_d8 | 317 / 813 / 32 / 8 | -209,656 / +0 | +0 / +0 | +30 / +0 / +0 | -0.35 | 0 |

最佳 PC-stride 配置是 `pc_stride_d8`：speedup 1.0051×，地址有用率 28.38%，
及时率 82.32%，PTE-line 流量 1.134×。
需求 walk 变化为 18.99%，但总 walk 放大为 1.002×；
这两个量必须同时解释。
`d4` 与 `d8` 只差 415 cycles（约 0.0017% baseline），但 d4 的 issued 数约为 d8 的 54%、DRAM 增量更小；
因此如果目标是性能/成本 Pareto 点，d4 比按原始 cycles 选出的 d8 更稳妥。d8 的 candidate queue 已达到 32-entry 上限，
p50/p95 排队 317/813 cycles，说明继续增大 lookahead 需要先做选择与节流，而不是继续扩 distance。

作为连接 SOTA 的机制对照，`adjacent_pte_eager` 在 demand leaf PTE 行返回后把其他有效 leaf 直接装入 PB，
其 speedup 为 1.0003×、PTE-line 流量 0.831×。
它不发起额外 PTE memory read，但会消耗 PB 容量和 fill bandwidth；它不是 SBFP，因为没有 sampler/FDT，
也没有在 prefetch-led walk 上继续利用 free PTE。
本 trace 上它的地址有用率仅 32.48%，unused/evicted 达 67.52%；这正是引入 SBFP 距离学习而非 eager 安装全部邻居的直接动机。

## 与 ATP+SBFP 的衔接

ISCA'21 的 ATP 组合 STP、H2P、MASP 三个预测器，并用每个预测器的 16-entry Fake PQ 训练选择/节流；
SBFP 则在一条 64B leaf PTE 行中的 7 个相邻 PTE 之间学习有用 free distance。
现有模型已经具备真实 64B PTE 行、有限 PB、共享 fill port、PTE cache/DRAM 竞争和逐 ticket 结果，
因此可以按以下顺序实现：

1. `NoFP → demand-only eager adjacent → full NaiveFP → SBFP`，先隔离 page-table locality 的贡献。
2. SBFP 增加 14 个 10-bit FDT counter、64-entry FA FIFO sampler、threshold=100 和全局 decay；
   同时作用于 demand 与 prefetch-led leaf walks。
3. 实现 STP `{-2,-1,+1,+2}`、H2P 和 64-entry/4-way MASP，并为每个配置 16-entry FA FIFO Fake PQ。
4. 加入 8/6/2-bit enable/select counters，形成 ATP；最终比较 PC-stride、ATP、PC-stride+SBFP、ATP+SBFP。
5. 保留我们的 PIM-specific 检查：当前指令 sibling VPN 抑制、CPU/PIM 分源准确率、最慢 PIM 子地址和共享资源副作用。

不能把论文报告的 speedup 直接搬到本实验：它使用筛选后的 TLB-intensive SPEC/QMM/BD traces，
而这里是完整 SmolLM2 1C1T ROI，且当前 Stage 5.3 已显示 perfect-L1 上限约 2.2%。

基线 cycles：24,806,885；完整机器可读结果见 `reports/stage5-stride-prefetch/results.json`。
