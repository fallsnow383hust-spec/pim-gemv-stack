# 2026-11-11：gem5 MMU 配置对齐当前 ChampSim 并重跑32B Oracle

## 用户目标与实现

用户要求“改变gem5的mmu配置到和最新的champsim配置一样再做实验”。当前资源参考为L1 DTLB MSHR8、STLB MSHR16、pending4、walker4；参考同时有四/五级，更新MSHR不自动改变级数。

独立 `gem5-extension` 仓库新增显式四/五级8/16 profile，补齐研究 `PimMmu` 的五级遍历、57位canonical检查、四级PWC、PB有限查询阶段及逐级PTE读计数。四级PWC2/4/32、五级1/2/4/32；其他TLB容量、相联度、延迟和端口与对应cfg逐项对照。22个标量加PWC/级数等共26个profile字段在实际config.ini审计，未从默认值猜测生效配置。

首批选用五级并启动7项；随后进一步核对“MSHR更新不自动改变级数”，因此补齐原32B四级深度的7项作为主对照。范围调整在四级启动前告知用户。两批各用自身新baseline，不混算级数/页表布局或旧4/4分母。

## 来源与合同

- 上游gem5固定 `fed0e07e930fecf1e73dce94dd44e69a5bf70c46`。
- 四级cfg SHA256 `378838f4a2efd209a67faad051889438cf15243a88cfa9b4c2cc8e659e9b215a`；五级 `8d04b4327c5e2e358d2a6ef2ca69cb5d5af125dde711bd944e876ccc8cf8d80a`，均为当前原项目cfg，小文件校验不涉及大trace/GGUF。
- 两批同一新二进制SHA256 `7a1684b06663e94a0cc41222271e0505195f339006f5402f98c35a40ae3ffd89`。五级正式源码冻结 `ae4f4a4`；实现与补齐四级配置已保存到独立分支 `codex/mmu-aligned-20261111`，阶段提交 `af34ae2743181612fde3a14824d00c35aa1649dc` 并已push/远端核验。
- 原Qwen32B `layer-001/warm1` ROI：总逻辑指令27,121,567、预热19,027,196、测量8,094,371、测量PIM476,160。保留原依赖和数据VA/PA范围，页表按profile深度重新生成；各7模式为none/l1/stlb/pwc/pte_l1d/pte_l2/pte_llc，不扩到其他ROI或整个模型。

这是SE trace驱动O3的自定义研究MMU实验，仍沿用理想PIM数据供给和64GiB原生DDR4；不是Linux FS或端到端整模型结果。FS原生PIM小核验收保留为独立路线。对齐容量/相联度/延迟参数，不等于两模拟器的调度、STLB完成、cache合并和DRAM实现完全相同。

## 资源、失败与验收

现场核实无旧模拟/编译进程、Linger=yes、785个既有RAM对象链接有效。磁盘当时空闲33,482,317,824字节，低于32GiB保留线。首次迁移提案被自动审批拒绝，因为未独立确认归档可恢复性；未执行。之后只归档并另用独立进程逐项核验899个成员，持久本地归档SHA256 `61870f776d754968cc2c84a040a57b247835449c50eb1eaab4d38b82a8f0af27`，3,043,054,199字节。再次审核获准后迁移旧ELF及可重建对象到RAM，保留同内容路径和恢复清单，释放3,833,536,872字节；历史输入/结果未删除或修改。重启后需从Windows持久归档恢复RAM链接；旧ELF需恢复到可执行文件系统后再复用。

构建2 jobs、CPU200%、8GiB、swap/core0；294.25秒成功，compact链接不原地覆盖历史冻结binary。共同97项门控全部通过：MMU29、O3/PIM7、四/五级Oracle各24、四/五级trace依赖/store顺序各3、五级100k前缀7。四级8/16另加3个trace和7个100k前缀门控，正式结果另行追加。

总模拟并行最多3条，各CPU100%/MemoryMax1GiB/swap0/core0；内存和磁盘保留32GiB，新任务磁盘准入33GiB，每项6小时。两个正式owner按批次顺序运行，避免叠加6条lane。无自动补跑旧失败/未启动项；当前新合同内未自动重试。

## 实验边界与证据

PB有限查询阶段已启用，翻译预取关闭、无PB生产者/填充，故PB命中0。两级MSHR均持有至完成，8/16仍使STLB活跃操作受L1的8项限制。与旧4/4相比同时更新了MSHR及PB路径，不能把所有变化只归因于MSHR。

正式完成后，以 `reports/gem5-mmu-aligned-20261111/RESULTS.json` 和 `REPORT.md` 汇总；完整小型config.ini审计、守恒、ROI与PTE数据在独立gem5仓库 `evidence/20261111/mmu-aligned-*-final.json`。本记录不将开发门控或正在运行的项目当成正式通过项。

## 阶段完成：五级7/7，四级已启动

五级七项全部通过：baseline28,513,706周期；L1 1.100393×、STLB1.091260×、PWC1.000348×、PTE-L1D1.081081×、PTE-L21.073485×、PTE-LLC1.050784×。各项26字段实际配置审计、完整ROI退休、PTE及提交完成守恒通过。baseline全程MSHR峰值8/8、walker4、pending4，PB命中0。

四级profile另10/10门控通过，服务器门控累计107项；本地13项单元测试及参考校验通过。五级owner收尾、现场无gem5后，四级正式合同 `a12f0088d0fbbe63cff997fe8e18b4140c643297d3f2951ec3e6c7867849eae7` 已启动，源码 `8a86ef9`。首批三个实际config.ini的26字段均匹配四级8/16；其结果尚待收尾追加。

## 最终完成：14/14通过

四级7/7、五级7/7均正常退出/drain，无正式失败、重试或资源中断，所有owner的active/waiting为空，现场无gem5进程。各项实际config.ini的26字段均匹配显式profile。十四项独立复核确认：原ROI退休工作不变、PTE/提交完成守恒、fault=0、无MSHR/walker/retry残留，指定Oracle确有动作且CPU/其他cache未被误强制；PWC仍保留末级计时PTE读取。

|模式|四级周期|四级加速比|五级周期|五级加速比|
|---|---:|---:|---:|---:|
|none|28,513,391|1.000000×|28,513,706|1.000000×|
|l1|25,912,519|1.100371×|25,912,282|1.100393×|
|stlb|26,129,458|1.091235×|26,129,152|1.091260×|
|pwc|28,504,438|1.000314×|28,503,800|1.000348×|
|pte_l1d|26,377,149|1.080988×|26,375,170|1.081081×|
|pte_l2|26,562,161|1.073459×|26,561,815|1.073485×|
|pte_llc|27,135,191|1.050790×|27,135,648|1.050784×|

每列只用自身baseline。四/五级表页数30,669/30,670，数据页数均15,652,692；baseline MSHR峰值8/8、walker4、pending4。四级walkerCapacityWait为8,195,203个操作×周期事件，非互斥CPU stall周期，不能直接扣总周期。

历史四级4/4 baseline40,214,982→新28,513,391周期，L1 Oracle25,912,343→25,912,519周期基本相近。因此各自L1 Oracle相对收益1.551962×→1.100371×，主要体现为baseline分母下降。MSHR与PB等路径共同更新，未执行MSHR单因素消融；不把该描述当作独占因果证明。

最终107项服务器门控、13项本地单元测试、来源cfg逐项核验及14项独立结果复核通过。报告生成器首次因f-string引号错误SyntaxError，已修复、语法验收后重生报告；未修改或重跑正式结果。结果在[完整报告](../../reports/gem5-mmu-aligned-20261111/REPORT.md)和[精简JSON](../../reports/gem5-mmu-aligned-20261111/RESULTS.json)。这仍是单ROI SE trace/O3、理想PIM数据，不能称为32B FS或整模型结果。

独立gem5仓库分支 `codex/mmu-aligned-20261111`，最终提交 `fda23e9f3ba4fcb342406507c870f3ee6f9b61c7` 已普通push且远端SHA独立核验。[源码及完整小型证据日志](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/fda23e9f3ba4fcb342406507c870f3ee6f9b61c7/docs/change-log/2026-11-11-mmu-aligned-four-level.md)。根项目只提交本任务日志、索引和精简结果，不含大输入或主工作区其他修改。
