# 2026-11-17　四路 32B 首个四层预热窗口与剩余用时

用户询问本批 14 个正式采样窗口何时完成。北京时间 10:50:01，第 1 层四层预热窗口退出 0，随后开始第 11 层四层预热。10:52:31 的服务器回执显示已通过 8 项，包括一层预热的全部 7 项及首个四层预热窗口。下文均为北京时间。[服务器计时、验收和运行现场](../../reports/pim-four-compute-full64-20261116/strata/layer-001-warm4/campaign-receipt.json)

## 同档的首个实耗

09:55:47 至 10:50:01 共 3,254 秒。连续预热 43,310,309 条，再测量 8,094,371 条，其中包含 476,160 条 PIM 指令。实测 18,473,554 个模拟周期，同一层一层预热时为 18,570,262 周期，本窗口加长预热后少 0.521%。比较使用同一 32B trace、166 个取指页和同一物理布局，四级页表、ITLB/DTLB/STLB MSHR 4/8/16、四个 PIM 计算组。此次没有修改模拟器或输入。模拟器源版本 `5ed34257cbeda4c08596b879fcecbef221284a14`。其余层的预热敏感性仍待配对实测。[四层预热原始输出](../../reports/pim-four-compute-full64-20261116/strata/layer-001-warm4/output.json) · [一层预热对应输出](../../reports/pim-four-compute-full64-20261116/strata/layer-001-warm1/output.json) · [二进制与配置版本](2026-11-16-pim-four-compute-strata.md)

服务器和本地输出 SHA256 均为 `8cbae47ebc1a919d425467cdcc992c1de380f735445c3b5bcda7b786eda1d1b0`。本地复核 stdout、冻结输入摘要、退休数与 PIM 数、取指和数据翻译、PTE 请求响应、队列排空及覆盖完整测量区间的并行度直方图。窗口内主机最低可用内存为 23.16 GiB，作业 swap 为零，采用 16 GiB 主机停跑线。[输入回执](../../reports/pim-four-compute-full64-20261116/strata/layer-001-warm4/input.json) · [模拟器日志](../../reports/pim-four-compute-full64-20261116/strata/layer-001-warm4/sim.log)

## 剩余工时

在 10:50:01 交接时，剩余 6 个窗口为第 11、32、53、64 层、token 入口和输出头，合计回放 248,051,462 条指令，含连续预热。首个四层预热窗口的实测速率折合每百万条 63.30 秒。按相同速度串行运行，余下约 4 小时 22 分，预计 **15:12 左右完成**。此前约 14:00 的估计采用一层预热窗口的速度。本次预测只有一个四层预热实耗样本，后续窗口吞吐、等待主机内存及重试会改变结束时间。[各窗口冻结边界](../../reports/pim-four-compute-full64-20261116/strata-contract.json) · [调度和内存阈值](2026-11-17-pim-four-compute-16gib-reserve.md)
