# Stage 5.4 PC-stride Translation Prefetch 与 ATP+SBFP 衔接计划

目标是在 Stage 5.3 的同一条真实 SmolLM2 1C1T CPU/PIM mixed trace 上回答三个问题：

1. 预测地址是否准确；
2. 正确预测是否足够及时；
3. 预取是否通过额外 walk、PTE/cache/DRAM 流量和共享资源竞争产生更大副作用。

## PC-stride 基线

预测器按 `PC + ASID` 记录已被 MMU 接受的 demand VPN。连续两次观察到相同的非零 VPN delta 后，
发起 `current VPN + delta × distance`。实验扫描 `distance={1,2,4,8}`，其他资源固定：

- 64-entry PB，2-cycle lookup；
- 32-entry candidate queue；
- 最多 4 个在途预取；
- 1 candidate issue/cycle；
- 64-entry FIFO PC history 与 recent-prefetch filter。

同一条多地址 PIM 指令已经显式给出的 sibling VPN 必须抑制，不能作为预测收益。

## 报告口径

- 地址有用率：`(timely + late) / issued`；
- 严格准确率：`timely / issued`；
- 及时率：`timely / (timely + late)`；
- timely lead：PB fill 到首次使用的周期；
- late remaining：需求到达并合并后仍需等待的周期；
- 副作用：总 walk、prefetch walk、PTE references、PTE 64B lines、DRAM reads、
  redundant、unused/evicted、MSHR/PTW/walker 反压和应用 cycles。

## ATP+SBFP 应用路径

论文：G. Vavouliotis et al., “Exploiting Page Table Locality for Agile TLB Prefetching,” ISCA 2021,
DOI `10.1109/ISCA52012.2021.00016`。

现有 `adjacent_pte` 已能在实际返回的 64B leaf PTE line 中发现其他有效 leaf，且不新增内存读，
但它是 demand-only eager install，不是论文的 SBFP。建议按以下阶段实现：

1. `NoFP / eager-adjacent / full-NaiveFP / SBFP`，独立验证 page-table locality；
2. SBFP：14×10-bit FDT、64-entry FA FIFO Sampler、threshold 100、counter saturation decay；
3. ATP：STP `{-2,-1,+1,+2}`、H2P、64-entry/4-way MASP；每个 predictor 一个 16-entry FA FIFO FPQ；
4. 8-bit enable、6-bit select-1、2-bit select-2 counter，动态选择或关闭预取；
5. 比较 PC-stride、ATP、PC-stride+SBFP、ATP+SBFP，并保留 CPU/PIM 分源和 PIM 最慢子地址指标。

当前阶段不复用论文的 reported speedup；论文筛选 TLB MPKI≥1 的 SPEC/QMM/BD traces，
而本实验使用完整 SmolLM2 ROI，系统配置和可优化上限均不同。
