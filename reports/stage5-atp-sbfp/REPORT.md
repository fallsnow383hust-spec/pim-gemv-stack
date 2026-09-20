# Stage 5.5：ATP + SBFP 对 PIM ISA 地址翻译的影响

状态：**passed**；运行节点：`server-MW54-HP0-000`。

本阶段使用与 Stage 5.3/5.4 相同的真实 3.99GB SmolLM2 1C1T CPU/PIM 混合 trace。
正式基线是 `baseline_no_prefetch`（No prefetch）；`adjacent_pte_eager` 被明确排除，所有 case 的
`adjacent_installs` 都必须为 0。PC-stride d4 仅作为已知参考点，新增机制是 ATP、SBFP 和 ATP+SBFP。

ATP 只在真实 demand STLB miss 上训练：H2P、MASP、STP 各有 16-entry FA FIFO Fake PQ，
8/6/2-bit counters 完成 enable/select。SBFP 使用 14 个 10-bit FDT、threshold=100 和 64-entry FA FIFO sampler；
同一 PIM ISA 已知的 sibling VPN 在真实 PQ、Fake PQ 和 sampler 输入前均被抑制。

## PIM ISA 主结果

| case | cycles | speedup | PIM DTLB miss | PIM STLB miss | PIM PB hit | PIM addr service avg | critical all-trans avg/p95 | slowest-tail avg/p95 | PIM ISA addr-ready→complete avg/p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 24,802,314 | 1.0000× | 36.88% | 83.28% | 0 | 115.17 | 186.56 / 721 | 4.68 / 5 | 517.88 / 1329 |
| pc_stride_d4 | 24,682,131 | 1.0049× | 33.24% | 82.35% | 21,082 | 88.73 | 152.34 / 627 | 3.90 / 5 | 490.36 / 1329 |
| atp_cold | 24,802,314 | 1.0000× | 36.85% | 83.27% | 216 | 115.16 | 186.55 / 721 | 4.66 / 5 | 517.79 / 1329 |
| sbfp | 24,788,857 | 1.0005× | 36.59% | 83.18% | 297,732 | 112.20 | 183.25 / 707 | 4.80 / 5 | 514.77 / 1331 |
| atp_sbfp_cold | 24,765,716 | 1.0015× | 34.97% | 82.69% | 275,725 | 102.69 | 171.21 / 660 | 4.60 / 5 | 509.96 / 1329 |
| atp_sbfp_mid | 24,770,159 | 1.0013× | 35.06% | 82.80% | 277,333 | 103.40 | 172.13 / 662 | 4.71 / 5 | 510.64 / 1329 |

PIM PB hit 是 demand STLB miss 后由真实 PQ 命中的数量；critical all-trans 覆盖一条 PIM ISA 的全部子地址，
因此 ATP/SBFP 的直接作用是把 STLB miss 后的 PTW 转成 PQ hit，而不是把该次访问改写成 STLB hit；
slowest-tail 单独衡量最慢子地址比次慢地址多阻塞多久。`addr-ready→complete` 是整条 PIM ISA 从地址可发起到执行完成的生命周期，
因此不会把某个平均地址延迟误当成 ISA 级收益。

## 预测准确、及时与副作用

| case | total issued | PIM-trigger issued | PIM useful accuracy | PIM timeliness | total useful accuracy | total timeliness | queue drop |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 0 | 0 | N/A | N/A | N/A | N/A | 0 |
| pc_stride_d4 | 28,439 | 27,324 | 33.33% | 70.78% | 32.50% | 71.21% | 0 |
| atp_cold | 293 | 70 | 44.29% | 93.55% | 51.54% | 98.01% | 0 |
| sbfp | 23,123 | 20,597 | 86.54% | 100.00% | 81.15% | 100.00% | 0 |
| atp_sbfp_cold | 31,916 | 28,073 | 68.80% | 99.27% | 64.11% | 99.31% | 0 |
| atp_sbfp_mid | 30,969 | 27,165 | 70.50% | 99.27% | 65.68% | 99.31% | 0 |

| case | demand/prefetch walks | total-walk/PTE-line amp./DRAM-read Δ | PTW admission avg/p95 | PTWQ wait avg/p95 | walker service avg/p95 | PTE hierarchy avg/p95 | walker saturated cycles |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 69,167 / 0 | 1.000× / 1.000× / +0 | 0.00/0 | 0.00/0 | 68.60/140 | 59.34/133 | 1,085,056 |
| pc_stride_d4 | 62,324 / 6,845 | 1.000× / 1.143× / +8 | 0.00/0 | 0.00/0 | 63.78/140 | 52.64/133 | 980,889 |
| atp_cold | 69,017 / 224 | 1.001× / 1.002× / +10 | 0.00/0 | 0.00/0 | 68.63/143 | 59.32/133 | 1,086,823 |
| sbfp | 50,344 / 0 | 0.728× / 0.760× / +0 | 0.00/0 | 0.00/0 | 91.46/162 | 76.34/133 | 1,060,303 |
| atp_sbfp_cold | 48,771 / 2,853 | 0.746× / 0.839× / +26 | 0.00/0 | 0.00/0 | 86.66/162 | 69.95/135 | 1,006,954 |
| atp_sbfp_mid | 48,870 / 2,927 | 0.749× / 0.841× / +27 | 0.00/0 | 0.00/0 | 86.68/162 | 69.84/135 | 1,012,478 |

预测正确性用 `(timely+late)/issued`；及时性用 `timely/(timely+late)`。副作用以额外 prefetch walk、
PTE cache/DRAM 延迟、PTW Queue 等待和 walker 饱和共同判断，不能只报告 demand walk 减少。

## ATP/SBFP 内部状态

| case | ATP enable/disable | selected H2P/MASP/STP | FPQ hit H2P/MASP/STP | final C0/C1/C2 | SBFP free | sampler/PQ inserts | sampler/PQ hits |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline_no_prefetch | 0/0 | [0, 0, 0] | [0, 0, 0] | 0/0/0 | 0 | 0/0 | 0/0 |
| pc_stride_d4 | 0/0 | [0, 0, 0] | [0, 0, 0] | 0/0/0 | 0 | 0/0 | 0/0 |
| atp_cold | 356/68,809 | [0, 139, 217] | [7437, 17353, 14031] | 91/0/3 | 0 | 0/0 | 0/0 |
| sbfp | 0/0 | [0, 0, 0] | [0, 0, 0] | 0/0/0 | 348,231 | 26,130/23,123 | 1,355/18,764 |
| atp_sbfp_cold | 32,180/36,909 | [0, 3806, 28374] | [27709, 28642, 33834] | 250/0/1 | 353,700 | 27,889/22,191 | 2,035/18,361 |
| atp_sbfp_mid | 29,964/39,107 | [0, 3639, 26325] | [27288, 28510, 33425] | 250/0/1 | 354,593 | 31,203/21,615 | 2,126/18,146 |

按程序 cycles，最佳非基线 case 是 `pc_stride_d4`：speedup 1.0049×；
其 PIM 平均地址服务延迟相对基线变化 -26.44 cycles，
PIM 最慢子地址的 all-translation 平均变化 -34.22 cycles，
整条 PIM ISA `addr-ready→complete` 平均变化 -27.52 cycles。
代价是其 total walk 仍为基线的 1.000×、PTE-line 流量放大到 1.143×；因此它是性能最佳点，不是流量最佳点。

`sbfp` 把 demand walk 降低 27.21%，且不产生额外 prefetch walk；
但程序 speedup 只有 1.0005×。它把容易命中的同 PTE-line walk 消除后，
剩余 walk 的 service/PTE 平均延迟反而升到 91.46/76.34 cycles；这是剩余样本更难的构成变化，不能误读为 SBFP 增加了 PTE 请求。
事实上其 total-walk 与 PTE-line 流量分别是基线的 0.728×/0.760×。

`atp_cold` 仅有 356 次 enabled、68,809 次 disabled，因此 cycles 与 baseline 完全相同；
这说明不能只说“加入 ATP”，必须同时报告 Fake-PQ 命中、enable 状态与 counter 初值。

ATP+SBFP 初始化敏感性：cold-zero speedup 1.0015×，midpoint speedup 1.0013×；
两者 cycles 相差 4,443。论文未明确给出 counter 初值，
因此主结论不能只选更有利的初始化；两组结果都保留在 results.json。

PIM 后端 latency=32、II=1、engine=1 仍是研究假设；这轮只改变地址翻译预取器，
不能把该假设当作已测得的硬件参数。PIM execution-latency 敏感性应作为独立实验，不与本轮预取机制归因混合。

论文机制来源：Veselý et al., *Exploiting Page Table Locality for Agile TLB Prefetching*, ISCA 2021。
完整机器可读结果：`reports/stage5-atp-sbfp/results.json`。
复现：`bash scripts/run_stage55_atp_sbfp.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。
