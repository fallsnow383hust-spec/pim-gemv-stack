# gem5 MMU 对齐后的 32B 原 ROI 实验

四级与五级各7/7通过，共14项；每列加速比仅以本列的baseline为分母。

|配置|四级周期|四级加速比|五级周期|五级加速比|
|---|---:|---:|---:|---:|
|none|28,513,391|1.000000×|28,513,706|1.000000×|
|l1|25,912,519|1.100371×|25,912,282|1.100393×|
|stlb|26,129,458|1.091235×|26,129,152|1.091260×|
|pwc|28,504,438|1.000314×|28,503,800|1.000348×|
|pte_l1d|26,377,149|1.080988×|26,375,170|1.081081×|
|pte_l2|26,562,161|1.073459×|26,561,815|1.073485×|
|pte_llc|27,135,191|1.050790×|27,135,648|1.050784×|

## 配置和输入

L1 TLB64项/4路/1周期，STLB1536项/6路/8周期；L1/STLB MSHR8/16，PTW pending4、walker4；PB64项/全相联/2周期；PWC四级2/4/32、五级1/2/4/32，均2周期。各项实际config.ini的26个profile字段逐项通过。

两级MSHR均持有至完成，因此STLB活跃操作上限仍受L1的8项限制；配置16项不代表能出现16个在途walk。PIM提交宽度2、CPU宽度4沿用原gem5合同。翻译预取关闭，PB有限查询但无填充，所有PB命中为0。

原输入layer-001/warm1：总逻辑指令27,121,567，预热19,027,196，测量8,094,371；测量PIM476,160。保留原ROI和依赖、156个数据VA/PA范围；页表按显式四/五级各自重新生成，表区0x04000000–0x10000000。64GiB双通道原生DDR4，2GHz O3，保留既有cache及PIM参数。

这是trace驱动SE研究MMU性能，非Linux full-system或整模型端到端结果；PIM矩阵/向量数据仍沿用理想供给。原生FS小核验收是另一条独立路线。

## 验收、来源和边界

同一二进制通过MMU29、原生O3/PIM7、四/五级Oracle各24、四/五级trace各3、五级profile原ROI100k七种模式，共97项；四级8/16 profile再通过3个trace与7个100k门控，合计107项。100k门控不计为正式结果。

正式14项均正常退出和drain，退休工作一致、PTE发出/返回守恒、提交/完成守恒、fault=0、无剩余MSHR/walker和重试。PTE Oracle仅作用于PIM所有者；PWC Oracle仍保留末级计时PTE读取。

运行二进制SHA256：`7a1684b06663e94a0cc41222271e0505195f339006f5402f98c35a40ae3ffd89`；固定gem5上游：`fed0e07e930fecf1e73dce94dd44e69a5bf70c46`。四/五级cfg SHA分别为`378838f4a2efd209a67faad051889438cf15243a88cfa9b4c2cc8e659e9b215a`、`8d04b4327c5e2e358d2a6ef2ca69cb5d5af125dde711bd944e876ccc8cf8d80a`。

原4/4结果保留。新旧差异同时包含MSHR、PB查询等合同更新，不能把所有周期变化只归因于MSHR；五级表布局不能与四级baseline混算。对齐MMU容量/相联度/延迟参数并不等于模拟器调度、cache合并和DRAM完全相同。没有将负收益或失败隐藏，也没有通过更改baseline寻找正收益。

总并行模拟最多3条，每条CPU100%/1GiB，swap/core0；保留主机32GiB内存/磁盘，新任务磁盘准入33GiB；未自动重跑。

## 小型原始证据

- `gem5-extension/evidence/20261111/mmu-aligned-four-final.json`
- `gem5-extension/evidence/20261111/mmu-aligned-five-final.json`
- `gem5-extension/docs/change-log/2026-11-11-mmu-aligned-four-level.md`
- `gem5-extension/docs/change-log/2026-11-11-mmu-aligned-five-level.md`

根项目RESULTS.json是上述验收结果的精简导出；完整小型证据在独立gem5仓库，未复制大型trace/模型。

## 与旧4/4结果的数值关系

历史四级baseline为40,214,982周期，新四级为28,513,391；L1 Oracle为25,912,343→25,912,519周期，基本相近。各自baseline计算的L1 Oracle加速比为1.551962×→1.100371×。相对加速比缩小主要表现为分母baseline下降。
本次同时更新MSHR及PB等路径，未运行MSHR单因素消融；以上仅描述已保存数字关系。

完整源码/小型证据：[codex/mmu-aligned-20261111 @ fda23e9f](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/fda23e9f3ba4fcb342406507c870f3ee6f9b61c7/docs/change-log/2026-11-11-mmu-aligned-four-level.md)，已远端核验。
