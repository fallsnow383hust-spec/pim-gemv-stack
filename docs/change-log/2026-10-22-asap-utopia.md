# 2026-10-22 · ASAP条件估计与Utopia负载子集完成

实验位于独立仓库[xeon-llm-perf](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/larger-model-perf-20261021/reports/asap-utopia-2026-10-22/REPORT.md)，分支`codex/larger-model-perf-20261021`，结果提交`485a276752c1594863bb68d3ca9f1a77802155c7`已普通推送GitHub；本地及服务器同提交。PIM/ChampSim/Virtuoso未启动新模拟。

- 原生GUPS/XSBench两家族、四输入规模，98次正式（63perf、35wall），最终7次gate通过；全部正式ROI零缺页、进程零swap、PMU running=100%。计时只围计算窗口，初始化/页准备/预热/验证不计。
- 小页退休读写STLB-miss MPKI：GUPS1/8GiB为75.489889/76.180208；XS约1/9GB为17.434123/21.585183。此前LLM decode为约0.02–0.09；同一Xeon可以呈现不同强度的翻译压力。
- GUPS1/8GiB和XS1GB的THP配对耗时减少22.095219%/29.883248%/14.149598%。8GiB GUPS THP仍61.257104 STLB MPKI，不能称无walk Oracle。9GB XS大页验收失败，只有小页正式结果。
- 旧LLM页策略原CSV逐项复核；按ASAP形式，在全部页策略时间差归因walk等额外假设下，7B A/B若消除一半关键路径walk成本，decode耗时投影下降2.131744%/2.004341%。需求walker活跃比例远小于页策略约4%的时间差，不能将投影作为已识别的纯walk损失。
- 既有GEMV-only未有同版页对照，14B旧页配对仍未完成，不补造Oracle。PIM计算和翻译关键路径与Xeon不同，不直接预测PIM收益。
- Utopia图3粗读RND约70、XS约15，与本机随机/查表负载同数量级；论文是选择高MPKI输入的模拟研究，源码、输入、页混合比例、ROI和事件语义不完全匹配，不能把差异全归因硬件。GraphBIG/DLRM/GenomicsBench未在本轮运行。

保留首次编译缺头文件、2次边界minor及2次XS THP准备失败。25次gate尝试共21通过4失败；修订可行性合同发生在任何正式样本之前，未降低95%页覆盖要求或按性能删样本。正式进程累计304.987秒，ROI合计50.674895秒。Linux28项检查通过，Windows26通过2跳过。

沿用40GiB地址空间、28GiB磁盘保留、24GiB MemAvailable、256MiB项目、180秒/单进程；未下载模型/大型输入或删除历史数据，私有MemorySwapMax=0。完成后现场无实验PID。最后检查服务器项目224MiB、卷剩余30.697GiB；前次导出时卷32.872GiB，两者是不同时间的现场值。

原始导出小档案SHA256 `ece34946ab87954a0fb41537446038b99e12fb4b26981fac93b7d879c33cab83`。Git archive、本地及服务器1209个报告文件SHA256一致；服务器原部署保留在stash `06d296d78f0965386596100834db3b6d1fe0a5eb`，未清除。

[完整方法、原始计数、配对时间、失败证据与图表](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/larger-model-perf-20261021/reports/asap-utopia-2026-10-22/REPORT.md)；[独立仓库修改日志](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/larger-model-perf-20261021/docs/change-log/2026-10-22-asap-utopia.md)。本主仓库只记录索引与摘要，不复制模型或trace。

用户目标：估计decode/GEMV翻译关键路径收益，在同机测Utopia内存密集负载并与LLM、论文比较。新增固定合同、上游固定版本、小型原生内核测量驱动、独立导出复算和标准科学绘图。详细源码/配置/哈希与验收前后行为见独立仓库报告。父仓库其余未提交源码不纳入本次提交。
