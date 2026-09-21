# Stage 5.6B：矩阵基址流、Tile 展开与 PIM 关键子地址分析

状态：**passed**。输入为与 Stage 5.3–5.6 相同的真实 SmolLM2 1C1T mixed trace：
3,990,211,226 bytes，SHA-256 `553db5719e54831d76c16ab247f1ddca4c287f202f4af953ac144418b1b14de5`。
本报告包含一次 trace-only 语义分析和一次加入关键列归因后的 No-prefetch timing baseline；不把离线页集合命中当作时序收益。

## 结论

现有 `pim_matrix_base_stride` 在 **VPN 域**训练，学到的主 stride 是 `0 page`，而真实完整矩阵基址的主 stride 是
`+64 B`。因此 d1 的 `91.65%` 是“未来基址仍落在同一 4KB 页”的页预测准确率，不是完整基址准确率；
若用预测 VPN 加当前 offset 展开 tile，只会重建当前 tile，新增页为 0。

若改成 **full-byte matrix-base stride**，d1 的完整基址准确率为 `94.61%`，同一 `kb` 内达到 `99.893%`；
但跨 `kb` 的预测准确率为 0，d1 的 6,392 个错误中 6,272 个（`98.12%`）来自跨 `kb` 边界。
仅把 `(stride, valid_outputs)` 加入 key 不足以解决该问题，因为 d1 的配置稳定率已有 `99.80%`。

即使 full-byte d1 基址正确，tile 间重叠仍很大：未来 tile 的 `95.24%` 页已属于当前 PIM ISA 的已知页集合。
预测器只找到 1,452 个新增且正确的页，precision 100%，但对所有未来新增页的 recall 只有 `2.02%`。

更重要的是，matrix base 仅在 `126 / 131,328 = 0.096%` 的 PIM ISA 中成为唯一最慢子地址。
这 126 次的平均独占 tail 是 423.15 cycles、合计 53,317 cycles；即使假设全部无代价且完全暴露，
相对 24,802,314-cycle baseline 也只是 `0.215%` 的宽松上界（理想 speedup `1.00215×`）。
因此下一步不应继续优化“base 页本身”，而应预测完整字节基址并只预取未来 tile 的**新增尾部页**。

## 1. PC + operand role 实际形成四条流

| PC | 动态 PIM 数 | 不同 base VPN | 页内 offset 数 | VPN-d1 raw | VPN-d1 准确率 |
|---|---:|---:|---:|---:|---:|
| `0x401000` | 34,632 | 2,463 | 64 | 29,721 | 91.77% |
| `0x401008` | 34,632 | 2,463 | 64 | 29,721 | 91.77% |
| `0x401010` | 31,032 | 2,262 | 64 | 26,520 | 91.52% |
| `0x401018` | 31,032 | 2,262 | 64 | 26,520 | 91.52% |

四个 PC 对应 lowering 中四个 PACC accumulator slot，因此 `PC + matrix-role` 自然把四条链分开。
这不是“预测器选择了四个架构寄存器”，而是 workload/lowering 的 PACC=4 产生了四个静态站点；它同时影响 ILP、
动态 PC 交错和预测训练，所以正式对比必须固定 PACC 数，并另做 1/2/4/8 sensitivity。

所有 131,328 条 PIM ISA 都是 column-major、32 outputs；其中 stride=1,152 B 占 80.26%，stride=3,072 B 占 19.74%。
每条 PC 流出现 64 种 base page offset，不能把页内 offset 当作常数。

## 2. VPN stride 与完整字节地址 stride

| distance | VPN raw coverage | VPN page accuracy | VPN exact-base accuracy | byte raw coverage | byte exact-base accuracy |
|---:|---:|---:|---:|---:|---:|
| 1 | 85.65% | 91.65% | 0.00% | 90.26% | 94.61% |
| 2 | 85.65% | 83.81% | 0.00% | 90.26% | 89.21% |
| 4 | 85.65% | 68.13% | 0.00% | 90.26% | 78.43% |
| 8 | 85.65% | 42.53% | 0.00% | 90.26% | 56.85% |

VPN predictor 的 112,482 个 raw prediction 全部来自 `delta=0 page`；byte predictor 的 118,536 个 raw prediction
全部来自 `delta=+64 B`。页边界把规则的 `+64 B` 流量化成大量 0 和偶发 +1 VPN，降低训练覆盖并丢失展开所需的 offset 进度。

d1 byte predictor 在同一 `kb` 内有 112,260 个可核对预测，其中 112,140 个正确（`99.893%`）；
跨 `kb` 的 6,272 个预测全部错误。需要 compiler/ISA phase 或剩余 tile-count hint 在边界前停止预测；
仅靠 stride confidence 会先错一次再重新训练，且 `(stride, outputs)` 配置通常不会在该边界变化。

## 3. 假想 layout-aware tile 展开

页集合使用当前 PIM 配置生成：`matrix_base + column_id × column_stride`，每个 column 64 B。
下面的 precision/recall 是离线地址集合指标，尚未包含 TLB resident、PTW 排队和及时性。

| distance | byte tile page precision/recall | 新增预测页 | 新增正确页 | 新增 precision | 新增 recall | 含新增 TP 的事件覆盖 |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 95.42% / 95.34% | 1,452 | 1,452 | 100.00% | 2.02% | 1.22% |
| 2 | 90.85% / 90.66% | 2,904 | 2,448 | 84.30% | 1.71% | 2.07% |
| 4 | 81.65% / 81.32% | 5,808 | 4,248 | 73.14% | 1.49% | 3.58% |
| 8 | 63.17% / 62.65% | 11,568 | 6,384 | 55.19% | 1.12% | 5.39% |

总 tile precision 看起来很高，主要因为当前与未来 tile 页高度重叠，不能作为预取器质量结论。
真正应优化的是 `predicted_future_tile − current_tile − resident/inflight translations`：d1 最保守且无错误新增页，
但覆盖面只有 1.22% 的预测事件；增大 distance 能发现更多新增页，却快速增加错误流量。

VPN predictor 加当前 offset 的展开结果在 d1–d8 中均为 **0 个新增页**，证明仅保留 VPN 状态不足以实现用户提出的
“预测 base 后读取矩阵配置展开 tile”。未来 predictor 至少需要保存完整 byte base 或 `(VPN, page_offset)` 与 byte delta。

## 4. Matrix base 是否阻塞整条 PIM ISA

No-prefetch baseline 中 matrix base 有 131,328 次翻译：DTLB miss 39,782 次，STLB miss 32,288 次，
服务延迟 avg/p50/p95 为 85.91/2/470 cycles。base DTLB miss 仅占全部 4,333,824 个 PIM 子地址翻译的 0.92%。

| 最慢子地址类别 | PIM ISA 数 | 占全部 PIM ISA |
|---|---:|---:|
| vector | 63,151 | 48.09% |
| 任意 matrix column | 68,177 | 51.91% |
| matrix column 31 | 50,355 | 38.34% |
| matrix base / column 0 | 126 | 0.096% |

在所有“matrix 为最慢”样本中，column 31 占 73.86%，matrix base 只占 0.185%。当前 pipeline 按 column 0→31、
再 vector 的顺序提交翻译；因此最后几列和 vector 更容易处在翻译 fanout 的尾部。base 通常最早提交，即使自身 miss 延迟高，
也常被其他子地址覆盖。只降低 base 平均延迟不能代表 PIM ISA 会更早完成。

## 5. 下一步机制

建议下一阶段使用以下定义，而不是直接放开当前 sibling 抑制：

1. 以 `(ASID, PC, matrix-role)` 索引 full-byte base history，训练 byte delta；主配置先采用 d1。
2. 增加可审计的 phase guard。优先考虑 compiler/ISA 提供的 `kb`/remaining-tile/epoch hint；配置 signature 单独不足。
3. 用预测 base、column stride、valid outputs 和 layout 展开未来 matrix tile 页集合。
4. 只保留 `future tile − current instruction known VPNs − L1/STLB/PB/inflight/recent` 的新增页。
5. 在有限预算下优先预测最后几列对应的新增页，而不是 base；单独核对是否覆盖真实最慢子地址。
6. 同时报告 exact-base accuracy、novel-page precision/recall、admission、timely/late、critical-subaddress coverage、
   PTW/PTE/DRAM 放大和 PIM ISA `address-ready→complete`，避免总 tile 重叠掩盖错误。

建议实验矩阵：No prefetch、旧 flattened PC-stride d4、byte-base-only d1、byte-tile-d1、phase-gated byte-tile-d1，
以及每次最多 1/2/4 个新增页的预算敏感性；PACC=4 固定为主结果，再补 PACC=1/2/8 sensitivity。

机器可读产物：

- `reports/stage5-pim-base-prefetch/base_stream_analysis.json`
- `reports/stage5-pim-base-prefetch/baseline_critical.json`

复现语义分析：

```bash
python3 scripts/analyze_stage56_matrix_stream.py \
  /absolute/path/to/mixed.jsonl \
  reports/stage5-pim-base-prefetch/base_stream_analysis.json
```
