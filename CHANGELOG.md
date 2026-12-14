# 实验与代码修改日志

从 2026-10-18 起，本地与 GitHub 同步记录；更早条目是依据已保存证据补建的历史索引，不代表当时已提交 Git。

## 2026-12-14 — 32B FS 按在途 STLB miss 拆分 DTLB 满周期

H8、H16、H32 满周期中，STLB miss 表为空的比例为 51.68%、12.51%、0%。进一步逐组核对随后是否命中。八组补测全部复现旧周期和既有 walker 标量。[联合计数与结论边界](docs/change-log/2026-12-14-gem5-fs-full-split.md)

## 2026-12-14 — 32B FS 仅 Handoff 扩容和 STLB Oracle

H32 与 H64 都是 19,058,128 周期，较 H16 少 284,685。O32 与 O16 同为 18,382,693 周期。保留引擎 32 项在途翻译上限。[配置、对照和验收](docs/change-log/2026-12-14-gem5-fs-wide-handoff.md)

## 2026-12-14 — gem5 FS 32B 完整首层 PIM STLB Oracle

关闭 SBFP、DP、L1 压缩和末级交接。8/16/4 对照加速 1.119584×，16/16/4 加速 1.122699×。两组均覆盖全部 PIM STLB 未命中，按本批各自的原生基线计算。[设置、原始周期和验收](docs/change-log/2026-12-14-gem5-fs-stlb-oracle.md)

## 2026-12-14 — gem5 FS 32B 关闭 SBFP，拆分 L1 扩容、DP 在途等待与命中触发

在 Leaf Handoff + 命中续训 DP 下，8→16 项加速 1.06607×，8 项单独消除在途合并等待加速 1.00344×。命中续训使 8 项在途合并减少 49.26%，端到端周期增加 0.50%。12 个正式条件通过，保留早期拒收与逐组补验。[结果、代码和证据](docs/change-log/2026-12-14-gem5-fs-dp-late-l1.md)

## 2026-12-11 — 32B gem5 FS 经典预取正式四组通过

同批原生 8/16/4，关闭 L1 压缩。SBFP 直填降 57.26% 后续行 STLB miss、0.73% 周期。阻塞 DP 等空槽增 2.98%、周期降 0.56%。组合降 69.97% miss、5.39% 周期。[正式结果和验收回执](docs/change-log/2026-12-11-gem5-fs-classic-tlb-prefetch-results.md)

## 2026-12-11 — gem5 原生 FS 32B 经典 TLB 预取基线摸底

复算 B0 末级响应等待占 PWQ 已占用槽位周期 94.05%。运行 32B 首层矩阵同行几何枚举，锁定三组正式口径。原生 SBFP、DP 和组合正式结果仍为零组。[计数、布局、版本和对照合同](docs/change-log/2026-12-11-gem5-fs-classic-tlb-prefetch.md)

## 2026-12-11 — gem5 原生 FS Strip-PTE 小样本验收暂停

候选 ELF 构建成功，四组小样本到达数值检查完成，LLC PTE 流量检查均被拒。保留失败回执，未派发正式组。[源码和证据](docs/change-log/2026-12-11-gem5-fs-strip-pte.md)

## 2026-12-04 — gem5 原生 FS 多核与 SE SMT 对照

72B 原生 FS 四项完成，双核基线处理相同两条流加速 1.61×。SE 六项 PIM 小测完成，同核双线程基线降 7.27% 周期。[拓扑、配置与实测](docs/change-log/2026-12-04-gem5-fs-multicore-smt.md)

## 2026-12-02 — 恢复 gem5 原生 FS 72B 首层实验

恢复输入后四组 4/4 通过。72B 整层基线 37,791,736 周期，仅压缩降 3.54%，仅末级释放降 3.64%，组合降 7.63%。[恢复与验收回执](docs/change-log/2026-12-02-gem5-fs-qwen72-recovery.md)

## 2026-12-01 — gem5 原生 FS 72B 完整首层四组对照

沿用 32B 的首层协议，扩大到 72B 真实权重，比较基线、L1 压缩、末级释放和两者组合。[实验范围、配置与验收](docs/change-log/2026-12-01-gem5-fs-qwen72-layer.md)

## 2026-11-30 — ChampSim 按完全不重合的矩阵页选择预取目标

先筛当前矩阵页无交集、再按不同 VPN 集合计数。首层六组 6/6 通过，第 4、16 个目标分别降 4.90%、5.98%。固定偏移 4 条时 96.40% 的矩阵页集合完全相同。[地址统计、对照与验收](docs/change-log/2026-11-30-champsim-disjoint-pim-prefetch.md)

## 2026-11-30 — ChampSim 跨指令预取改在当前翻译提交后

在当前 PIM 的全部需求翻译提交后触发，并排除当前指令的同页。首层六组 6/6 通过，提前 1/4/16 条分别降 1.34%/1.51%/2.23%，同循环跨 PC 降 0.87%。[触发规则、对照和验收](docs/change-log/2026-11-30-champsim-pim-prefetch-after-demand.md)

## 2026-11-30 — ChampSim 跨动态 PIM 指令的准确翻译预取

首层六组 6/6 通过。下一条动态 PIM 降 1.32%，同循环跨 PC 降 0.85%，提前 16 条并走真实 MMU 降 2.51%，理想及时缓冲降 9.17%。[配置、验收与结果](docs/change-log/2026-11-30-champsim-cross-pim-prefetch.md)

## 2026-11-30 — ChampSim 完全准确的 PIM 页翻译预取

首层六组 6/6 通过。固定最远提前量降 1.04%，拥塞自适应降 0.96%，滚动预取慢 0.43%。所有候选均获真实后续需求确认。[方案、资源争用和实测](docs/change-log/2026-11-30-champsim-perfect-pim-prefetch.md)

## 2026-11-27 — gem5 原生 FS 32B 完整首层四组

原生 Linux/O3 完整首层四组 4/4 通过。仅压缩降 2.55%，仅末级释放降 2.91%，两者组合降 7.31%。[输入、配置与验收](docs/change-log/2026-11-27-gem5-native-fs-qwen32-layer.md)

## 2026-11-26 — 32B 共享 PTW 36/36 收尾

连续 64 层余下两项验收通过，完整 token 三档预热下组合优化周期降幅均约 7.54%。完整预热下仅压缩降 0.30%，仅末级释放降 4.28%。[收尾回执、三档对照及哈希](docs/change-log/2026-11-26-shared-ptw-32b-final.md)

## 2026-11-25 — 32B 首层同窗比较及矩阵专用 TLB Oracle

同一首层回放，ChampSim 的末级释放／矩阵 Oracle 降幅为 4.21%／10.19%，gem5 SE 为 3.10%／9.12%。另实测原生 FS 单条 GEMV 的矩阵 Oracle 降幅 23.86%。[三种配置、同窗验收和原生结果](docs/change-log/2026-11-25-qwen32-layer-matrix-oracle.md)

## 2026-11-25 — 32B 共享 PTW 完整 token 四组验收

正式验收 34/36，失败 0 项。整 token 预热的连续 64 层加速比为仅压缩 1.003035×、仅末级释放 1.044768×、组合 1.081557×。两个短预热的组合组在跑，三条重复回放已停。[周期、调度修复和现场证据](docs/change-log/2026-11-25-shared-ptw-32b-full-token.md)

## 2026-11-24 — 32B 调整内存准入并增至六核并行

20:52 启动 CPU 18 的整 token 预热仅末级释放组。新增通道配置门槛 15 GiB，含主机保护和单路上限的实际启动线 31.5 GiB。已现场核验六核并行。[配置和核验](docs/change-log/2026-11-24-shared-ptw-32b-memory-admission.md)

## 2026-11-24 — 32B 连续 64 层增至五核并行

20:33 为已有优化用例增加两条通道。20:38 已核验五核并行，两条整 token 预热优化组与三条基线同时运行。[独立调度、内存限额与验收回执](docs/change-log/2026-11-24-shared-ptw-32b-five-lanes.md)

## 2026-11-24 — 32B 连续 64 层增至三核并行

20:08 新开 CPU 22 通道，与 CPU 16、20 分别跑连续 64 层的末 4 层、末 1 层和整 token 预热基线。现场验收 28/36 项，失败 0 项。[资源、调度与现场回执](docs/change-log/2026-11-24-shared-ptw-32b-third-lane.md)

## 2026-11-24 — 共享 PTW 的 32B 正式回放完成七窗

七窗 28/28 项于 16:44 验收。基线归一后的加权加速比为仅压缩 1.002671×、仅末级释放 1.045349×、组合 1.081618×。19:02 核验连续 64 层整 token 预热基线和末 1 层预热基线分别完成测量指令的 33.0% 和 23.0%。[加权周期和验收回执](docs/change-log/2026-11-24-shared-ptw-32b-seven-window-results.md)

## 2026-11-24 — 共享 PTW 的 32B 回放完成第 32、53 层配对

截至 14:17 已验收 17/36 项，失败 0 项。第 32、53 层组合组分别为 1.080237× 和 1.083802×，连续 64 层基线预热 57.9%。[新增配对及运行现场](docs/change-log/2026-11-24-shared-ptw-32b-layer32-53.md)

## 2026-11-24 — 共享 PTW 的 32B 正式回放验收首批两个窗口

截至 12:23 已验收 8/36 项，失败 0 项。第 1、11 层四组齐全，组合组分别为 1.080611× 和 1.080602×。连续 64 层基线正在预热（28.0%）。[配对周期和现场证据](docs/change-log/2026-11-24-shared-ptw-32b-first-results.md)

## 2026-11-24 — 启动单引擎共享 PTW 的 32B 正式对照

10:29 启动七窗和连续 64 层两条正式回放通道。共登记 36 项，覆盖 8/16 基线、仅 L1 压缩、仅末级释放和两者组合，另测两档完整 token 预热敏感性。[配置、窗口和现场证据](docs/change-log/2026-11-24-shared-ptw-32b.md)

## 2026-11-23 — 为四级 ChampSim 加入单引擎共享 PTW

当前四级配置采用 1 个引擎、最多 4 个活动 walk、4 项有界 PTW MSHR 和 4 项 pending。定向夹具与四种模式的配对短测通过。[实现、配置和验收](docs/change-log/2026-11-23-champsim-shared-ptw.md)

## 2026-11-23 — 核验 32B 连续 64 层六项结果与 72B 终止状态

32B 三个预热档的 6/6 次已验收。8/16 基线对比 1088/1088 加末级释放，连续完整 token 加速为 1.062245–1.062258×。72B 采集及流式回传失败，正式计时 0/35。[结果、配置、PTW 路径与现场回执](docs/change-log/2026-11-23-mmu-results.md)

## 2026-11-18 — ChampSim 七窗 L1 DTLB MSHR 压缩与末级释放

七窗的 14/14 项正式实验于 2026-11-18T18:14:40+0800 验收。仅 L1 压缩 1.002671×，压缩加末级释放 1.081618×，相对已开启末级释放的独立压缩增益为 1.034696×。[七窗周期、容量等待与归因](docs/change-log/2026-11-18-champsim-l1-group.md#七窗正式结果)

补上有限 8/16 条目下的实际压缩机制。两组 7 窗共 14 项，分别测仅 L1 压缩与压缩加末级释放。完整重建、乱序和跨页功能测试，以及两个关闭压缩模式的逐字段短 trace 对照通过，15:22 注册正式调度。[实现、输入、对照与证据](docs/change-log/2026-11-18-champsim-l1-group.md)

入口窗口测量段有 464,252 条 CPU 指令，保留真实的零矩阵请求。15:37 启动第 1 层有限容量压缩的正式回放。[验收口径与运行核验](docs/change-log/2026-11-18-champsim-l1-group.md#入口窗口与正式回放核验)

16:15 第 1 层的两个机制均完成。仅压缩相对 8/16 基线为 1.002131×，组合为 1.080611×。在已释放末级的情况下，加入压缩为 1.035114×。[第 1 层正式配对](docs/change-log/2026-11-18-champsim-l1-group.md#第-1-层首对正式结果)

## 2026-11-18 — 取消 MMU 独立在途 PTE 行门限，重新配对 32B 基线与 Oracle

保留同一物理行合并、按消费者返回和共享缓存/DRAM 的背压。8 个 VPN 的乱序返回测试通过，七种配置的 28 次短仿真通过。13:34 启动四级页表、四路 PIM、七窗 49 项正式重测，每个 Oracle 使用本批重新测量的 8/16 分母。[机制、逐项参数、失败修复及正式证据](docs/change-log/2026-11-18-champsim-pte-downstream.md)

14:00 第 11 层的两组正式配对均通过。相对本层重测基线，8/16 仅释放末级等待加速 1.044642×，1088/1088 加释放为 1.103130×；三者在途行峰值依次为 4、8、83。[逐项旧新周期](docs/change-log/2026-11-18-champsim-pte-downstream.md#第-11-层首批正式配对)

## 2026-11-18 — PTW 容量 21 项完成与连续 64 层首对结果

七窗加权中，只扩 walker 增量加速 1.004800×，再扩队列无额外收益，放宽在途 PTE 行后为 1.041290×。相对匹配的 8/16 基线累计为 1.105913×。连续 64 层、预热完整 token 的组合 Oracle 加速 1.062245×，全层进度 2/6。09:31 核验 72B 仍在采集，正式计时 0/35。[结果、分母、验收及边界](docs/change-log/2026-11-18-ptw-capacity-complete-and-full64.md)

## 2026-11-17 — 在 MSHR 扩容与末级释放之上测 PTW 容量

32B 第 1 层三项正式对照均已完成。仅扩 walker 节省 89,033 周期，再扩队列节省 0 周期，再放宽 MMU 在途 PTE 行数节省 385,211 周期，合计增量加速 1.027821×。第 11 层三处一起扩容后增量加速 1.042590×。20:48 时 32B 已完成 4/21，72B 原生输入已恢复采集，正式计时 0/35。[逐项对照、实际等待和证据](docs/change-log/2026-11-17-mshr-ptw-capacity-oracle.md)

## 2026-11-17 — Qwen2.5-72B 原生 decode 七窗采样已排队

从 80 层预选第 1、14、40、66、80 层，另测入口和输出头。两种配置共 14 项，等待 32B 让出采集核。三个短 trace 对照已通过，72B 正式结果为 0 项。[输入、存储边界、计时配置与现场证据](docs/change-log/2026-11-17-qwen72b-sampled-decode.md)

## 2026-11-17 — 32B 从五个代表层扩展为连续测量完整 64 层

15:49 启动无筛层采集。两条计时通道已就绪，分别执行 8/16 基线和 1088/1088 加末级释放，三种预热共六项。16:06 仍在 prefill。服务器文件与流式输入的小样本对照已通过。前批分层基线 14/14 已复核。[全模型范围、现场回执及旧结果比较口径](docs/change-log/2026-11-17-qwen32b-full-decode.md)

## 2026-11-17 — 四路 32B 翻译 Oracle 的 28 项全部通过

七窗加权整 token 估计中，仅扩 DTLB／STLB MSHR 加速 1.00387×，仅释放末级等待 1.03958×，两者组合 1.06206×，仅 PIM 数据在 L1 命中 1.12937×。四层预热对照已到最后一个输出头窗口，独立基线已通过 13/14 项。[整 token 结果、各窗口配对和正式回执](docs/change-log/2026-11-17-pim-four-compute-oracle-results.md)

## 2026-11-17 — 四种 32B Oracle 扩至四个物理核，首批正式结果通过

核 4、8、16、20 同时执行独立的正式 Oracle，核 6 继续基线。11:54 已通过 6/28 项。第 1 层仅 PIM L1 命中、仅扩容、仅末级释放、扩容加释放分别加速 1.1134×、1.0031×、1.0379×、1.0599×，均对照该层 18,570,262 周期的四路基线。[四核分工、逐项配对和原始结果](docs/change-log/2026-11-17-pim-four-compute-parallel-oracles.md#四条-oracle-通道与正式回执)

## 2026-11-17 — 四路 PIM 的 32B Oracle 分到两个物理核，与基线并跑

四种 Oracle 各使用已验收的一层预热七窗，共 28 个正式对照。CPU 取指和数据正常翻译。已核实物理核 4、8 同时执行首层的 PIM L1 命中与 MSHR 扩容加末级释放，核 6 继续四层预热基线。基线第 11 层四层预热也已通过。[配置、实际并行与验证](docs/change-log/2026-11-17-pim-four-compute-parallel-oracles.md)

## 2026-11-17 — 四路 32B 分层基线首个四层预热窗口通过

10:50:01 第 1 层四层预热通过，实耗 54 分 14 秒，第 11 层随即开始，全批已通过 8/14 项。以首个同档窗口的速度估算，14 项预计北京时间 15:12 左右完成。[正式回执与工时估算](docs/change-log/2026-11-17-pim-four-compute-strata-warm4.md)

## 2026-11-17 — 四路 32B 实验启用 16 GiB 主机内存停跑线，1 层预热七项通过

本批运行中低于 16 GiB 才触发主机内存保护，新窗口沿用 17 GiB 启动预算，可用内存达到 33 GiB 即可入场。服务器实测降到 23.82 GiB 后，同一模拟器仍在执行。7 项已完成结果均已核验，4 层预热的第 1 层已经接续。[部署、边界验证与完整首档分层结果](docs/change-log/2026-11-17-pim-four-compute-16gib-reserve.md)

## 2026-11-17 — 四路 32B 分层基线 6/14 通过，输出头已恢复运行

1 层预热下的第 1、11、32、53、64 层和 token 入口均已验收。昨晚 21:11 主机内存保护中止了输出头，今早 09:32 在原资源限制下从该窗口重新开始。五个实测层的四组 PIM 同时计算占 57.46%–57.89%。[逐窗结果、中断证据与接续记录](docs/change-log/2026-11-17-pim-four-compute-strata-recovery.md)

## 2026-11-16 — 四路 32B 分层基线前两个正式窗口通过

第 1、11 层的 1 层预热窗口分别用时 19 分 26 秒和 12 分 58 秒，实测 18,570,262 和 18,460,493 个模拟周期。第 32 层已于 20:02:20 接续。按完成窗口的吞吐和剩余工作量，当前 14 项预计北京时间 11 月 17 日约 01:10 结束。[实耗、估算依据与原始回执](docs/change-log/2026-11-16-pim-four-compute-strata.md)

## 2026-11-16 — 四路 PIM 的 32B 分层正式基线启动

19:29:56 在 pim-server 启动真实模型首层。复用同一 decode token 的入口、第 1/11/32/53/64 层和输出头，七个窗口各做 1 层与 4 层连续预热，共 14 项。全部采样输入已校验并就绪，统一 166 个代码页、四级翻译和 DTLB/STLB MSHR 8/16。[采样权重、启动证据与结果口径](docs/change-log/2026-11-16-pim-four-compute-strata.md)

## 2026-11-16 — 四路 PIM 计算通过 O3 验收，测量合同扩展到完整 64 层

新参考配置采用 4 个独立计算组，总等待队列 32 项、结果缓冲 4 项、返回通道 2 条，DTLB/STLB MSHR 8/16。四个不同 PC 经完整 O3/MMU 入口，实际计算峰值为 4，重叠 93 周期。新增全量采集与连续 64 层回放入口，默认完整 token 预热并支持前 1/4 层对照。现有筛选输入会被拒收，完整 64 层正式性能仍待全量 trace。[修改、验收、输入缺口与版本](docs/change-log/2026-11-16-pim-four-compute-full64.md)

## 2026-11-16 — 后续汇报采用 DTLB/STLB MSHR 至少 8/16 的结果

按用户指定，ChampSim 与 gem5 的默认进展、总结及比较采用 DTLB MSHR >= 8 且 STLB MSHR >= 16 的结果，标准基线为 8/16，扩容配置继续纳入。较小容量的原始数据与历史报告归档保留，ITLB 容量单独注明。规则已写入项目说明与汇总入口。[范围、来源与验收](docs/change-log/2026-11-16-mmu-report-scope.md)

## 2026-11-16 — 四级 32B 容量＋末级释放与全 L1 TLB 命中 Oracle 两项完成

同一完整 ROI，原基线 29,554,469 周期。DTLB／STLB 1,088／1,088＋释放为 28,559,593 周期（1.034835×），CPU 取指及 CPU／PIM 数据全 L1 命中为 27,911,785 周期（1.058853×，0 次 walk／PTE 读）。两项退出码为 0，原始输出已独立核验。[正式结果、归因和可复算数据](docs/change-log/2026-11-16-champsim-tlb-oracles.md)

## 2026-11-16 — DTLB／STLB MSHR 容量 Oracle＋末级释放正式结果

四级 32B 完整 ROI 为 28,559,593 周期，较原基线加速 1.034835×。两级 MSHR 容量阻塞均为 0，相比 16／32 同样开启释放则增加 5,311 周期。全命中组已接续。[同容量与同机制对照](docs/change-log/2026-11-16-champsim-tlb-oracles.md)

## 2026-11-16 — 四级 32B 的 TLB MSHR 容量＋末级释放及全 TLB 命中 Oracle 启动

真实 trace 小样本与协议门控通过。容量组合放开 DTLB／STLB 的 MSHR 至 1,088 项，ITLB 固定 4 项。全命中覆盖 CPU 取指、CPU 数据和 PIM 数据。用户批准独立内存盘，09:49:07 启动首项完整 ROI。[定义、基线、运行范围与回执](docs/change-log/2026-11-16-champsim-tlb-oracles.md)

## 2026-11-15 — 四级 32B 末级释放与 MSHR 扩容四项正式对照完成

四项均通过。在 DTLB／STLB MSHR 为 8／16 和 16／32 时，末级 PTE 读被接受后释放 walker 分别节省 669,552 和 998,137 个程序周期，加速 1.023180× 和 1.034956×。仅扩容节省 2,050 周期，释放收益随扩容增加 328,585 周期。[完整归因、排队计数与原始输出](docs/change-log/2026-11-15-champsim-leaf-wait.md)

## 2026-11-15 — 四级 32B 原容量末级释放对照验收

DTLB／STLB MSHR 为 8／16 时，等待末级 PTE 返回占已用 walker 槽位周期的 93.36%，其中 DRAM 返回路径占已用槽位的 84.86%。释放后程序节省 669,552 周期，同容量加速比 1.023180×。已接续 16／32 对照。[计数定义与正式原容量配对](docs/change-log/2026-11-15-champsim-leaf-wait.md)

## 2026-11-15 — 五级 32B 邻域合并完成，四级末级等待正式对照接续

五级基线与邻域合并版均验收，周期为 29,554,644／28,888,743，组内加速比 1.023051×。四级末级等待对照的第一项随后于 15:33:35 启动。[五级正式结果](docs/change-log/2026-11-15-champsim-official5-32b.md) · [四级实验记录](docs/change-log/2026-11-15-champsim-leaf-wait.md)

## 2026-11-15 — 四级 ChampSim 末级 PTE 等待计数与 MSHR × 释放 Oracle 对照

原 32B 控制的末级 PTE 等待占已用 walker 槽位周期的 89.22%–93.67%。增加按返回来源的精确计数，在 8/16 与 16/32 容量下分别比较持有与释放。四项真实 trace 小样本通过，完整 ROI 四项另行排队。[计数定义、干预时点与实测数据](docs/change-log/2026-11-15-champsim-leaf-wait.md)

## 2026-11-15 — ChampSim 官方参数参考的五级 32B 对照启动

按用户指定的官方单核示例深度和可映射的 MMU 参数，新建五级基线与邻域合并对照。实际配置、冷热取指、共享 STLB、PIM 及两项小样本验收通过，14:44:52 正式基线启动。[参数映射、运行范围与回执](docs/change-log/2026-11-15-champsim-official5-32b.md)

## 2026-11-15 — 四级共享 STLB 的 32B 邻域合并对照完成

同一原始 `layer-001/warm1` 的两项均验收。测量周期从 29,554,469 降至 29,292,616，加速比 1.008939×，节省 261,853 周期。[正式结果与核验](docs/change-log/2026-11-15-champsim-itlb-32b-complete.md)

## 2026-11-15 — 32B 四级共享 STLB 基线验收，邻域合并开启版接续

原控制器在基线收尾时读取 `/proc` 失败。核对原始输出、最终日志、工作量和请求完成数后，保留正式基线的 29,554,469 个测量周期。14:01 单独启动开启版，14:05 已进入预热。[基线结果、故障与接续证据](docs/change-log/2026-11-15-champsim-itlb-32b-recovery.md)

## 2026-11-15 — 四级共享 STLB 的 ChampSim 32B 正式对照启动

原 layer-001/warm1 先跑新 baseline，再跑 neighborhood。服务器小样本 2/2 通过，11:16:52 基线取得资源并启动，已核实模拟器进程、CPU 推进与零 swap。[范围、启动证据和比较规则](docs/change-log/2026-11-15-champsim-itlb-32b-pair.md)

## 2026-11-13 — 四级 ChampSim 基线加入取指翻译

真实 O3 取指请求经独立 ITLB，与数据侧共用 STLB、PTW 及计时 PTE 访存。Linux 门控通过：同一条数据 load 从 walk 变为共享 STLB 命中；单条 PIM GEMV 翻译了 2 个矩阵页和 1 个向量页，主机操作数读取为 0。未启动新 32B 正式批次。[实现、门控与结论边界](docs/change-log/2026-11-13-champsim-itlb-four-level.md)

## 2026-11-13 — ChampSim 官方与项目 MMU 微架构对照图

按一次数据地址翻译的顺序绘制两套结构，标出 TLB、MSHR、页表缓存和在途 PTE 请求的主要字段。项目图采用四级 8/16 配置，按源码核实 STLB、PB、PTW 的先后顺序。[PPT、来源与核对说明](docs/change-log/2026-11-13-champsim-mmu-architecture.md)

## 2026-11-12 — gem5自然PWC提前释放Oracle配对完成：1.031977×

同一32B原ROI：28,513,391→27,629,879周期，减少3.0986%；walker平均持有45.453→2.923周期。212项有效门控、核心2项完整ROI独立复核通过；额外handoff因32GiB主机保护中断，保留原证据、未重跑。当前本项目无模拟进程，仍为SE研究MMU。[结果、失败、资源与边界](docs/change-log/2026-11-12-gem5-pwc-leaf-oracle.md)

## 2026-11-12 — gem5 L1 stride压缩＋L2末级交接四组完成

同一32B原ROI：仅压缩1.017379×、仅交接1.032328×、组合1.073750×（周期减6.8684%）。176项门控及四项独立复核，原Cancelled误拒收记录保留、无重跑；同时报告状态成本与cache压力。SE/单ROI/非等面积，当前无模拟进程。[实现、结果和复核](docs/change-log/2026-11-12-gem5-stride-leaf.md)

## 2026-11-11 — gem5四/五级8/16对齐实验14/14完成

原32B layer-001/warm1各7项，四/五级baseline28,513,391/28,513,706周期，L1 Oracle1.100371×/1.100393×；107项服务器门控、26字段实际配置审计及14项独立复核通过。无正式失败/重跑，当前无模拟进程；SE与FS分列。[完整结果、来源与边界](docs/change-log/2026-11-11-gem5-mmu-aligned.md)

## 2026-11-11 — gem5对齐四/五级8/16 MMU并进入32B原ROI对照

补齐显式profile、五级遍历和PB查询，97项共同门控通过。原32B四级深度主对照与五级单列，各7模式、各用自身baseline，总模拟最多3条。[实现、范围和验收](docs/change-log/2026-11-11-gem5-mmu-aligned.md)

## 2026-11-11 — neighborhood-aware32B正式配对完成：1.008912×

当前8/16 MSHR、同程序/布局/原layer-001 warm1，baseline 29,471,587周期、开启版29,211,259周期，周期减少0.8833%。保留磁盘保护中断，仅重试失败项，2个有效配置结果通过；限定本单ROI。[结果、证据和边界](docs/change-log/2026-11-11-neighborhood-speedup.md)

## 2026-11-11 — 服务器原生MMU配置现场核验

CPU2 CPUID确认Xeon674X的4KiB读TLB96项/6路、两项STLB各1024项/8路；高地址映射确认当前Linux五级页表。walker及翻译MSHR容量仍未知，不能代入模拟器8/16/4配置；未改系统或重跑实验。[原始数据、解码及边界](docs/change-log/2026-11-11-server-native-mmu-inventory.md)

## 2026-11-11 — 后续ChampSim基线参考固定为8/16 MSHR

按用户要求采用L1 DTLB MSHR8、STLB MSHR16、pending4、walker4；更新通用JSON，新增四/五级显式cfg及当前入口。导出与来源校验通过，旧4/4仅保留为历史条件，未启动或重跑正式实验。[更新、验证和比较规则](docs/change-log/2026-11-11-champsim-baseline-mshr8-16.md)

## 2026-11-11 — ChampSim邻域遍历合并：缓冲映射与原型验收

核对论文PL/PA/CL，候选限定PTWQueueWait/WalkWait；独立MMU原型默认关闭，83项旧回归及23项新协议用例通过。4/4/4微测试PTE请求20→5但事务5、周期89不变；最终门控与来源见记录，未改旧正式实验或gem5。[实现、验收与边界](docs/change-log/2026-11-11-champsim-neighborhood-walk-coalescing.md)

## 2026-11-11 — PIM的Linux FS原生MMU及计时数据小核通过

Linux/O3实际执行19条PIM退休、961条64B计时读全部返回，功能性操作数读取0；跨页数值、累加、脏CPU数据、缺页/权限/重映射及drain通过，SE共享接口7/7回归通过。正式32B FS仍0项。[实现、资源和验收记录](docs/change-log/2026-11-11-gem5-full-system-pim-interface.md)

## 2026-11-11 — Linux full-system＋原生O3/MMU首个验收通过

Linux5.4.49真实启动并切O3；64页、权限SIGSEGV、同VA重映射及32×32 BF16 GEMV检查通过，正常退出/drain。实际配置full_system=true、X86MMU，无trace/自定义MMU。旧SE结果保留；FS PIM和32B性能尚未接入。[结果、源码、资源及边界](docs/change-log/2026-11-11-gem5-full-system-native-bringup.md)

## 2026-11-10 — gem5 MMU/Oracle实际配置及同ROI差异核查

读取正式config.ini并对照同一layer-001/warm1：PTE逻辑读数244,599/244,589近似相同，L1 Oracle收益6.0723%/35.5654%差异最大。记录FIFO、提交宽度、STLB完成及CPU请求流未对齐；未消融量化，未改配置或重跑。[配置、Oracle干预和证据边界](docs/change-log/2026-11-10-gem5-mmu-oracle-comparison.md)

## 2026-11-10 — gem5 full-system迁移评估与原生O3/PIM验收路线

核查原生walker、FS接口、64GiB地址映射和服务器条件；建议Linux小核、FS PIM和显式数据流分阶段推进。当前用户无KVM读写权限、磁盘保留线以上仅约0.86GiB；未下载镜像或启动FS。原SE首批7项保留。[评估、证据和待办](docs/change-log/2026-11-10-gem5-full-system-assessment.md)

## 2026-11-10 — gem5原32B单层ROI首批7/7正式完成

保留原layer-001/warm1预热/测量和依赖；接通O3 trace、计时MMU/PTE及PIM。原5项保留，修复PTE Oracle驱逐协议并验收68项后接续2项，合计7/7；历史2次失败保留。自身基线40,214,982周期，L1/STLB加速1.5520×/1.0713×。仅此ROI，非全模型。[完整结果、版本及边界](docs/change-log/2026-11-10-gem5-first-original-roi.md)

## 2026-11-10 — gem5原生O3/PIM 7/7通过，原32B ROI trace接入推进

21项MMU回归通过；完整layer-001/warm1输入已转换，trace执行/drain已通过。六Oracle首轮18/24，缓冲区修复与正式资格验收继续；32B正式结果0项。[实现、失败和可比性](docs/change-log/2026-11-10-gem5-o3-trace-frontend.md)

## 2026-11-10 — gem5计时MMU 21/21通过，推进O3/PIM接入

PTE真实timing请求、有限MSHR/PTW/walker、合并与重试微测试通过；x86构建成功，O3/PIM源码进入编译验收。32B正式结果仍0项。[实现与验收边界](docs/change-log/2026-11-10-gem5-timed-mmu-and-o3.md)

## 2026-11-10 — gem5基础构建完成，通用内存计时验收通过

10:19构建成功；11:22小样本完成1,000次读/578次写并正常退出。PTE/PIM/O3尚未验收，32B gem5结果仍0项。[现场结果与阶段边界](docs/change-log/2026-11-10-gem5-base-build-accepted.md)

## 2026-11-10 — 完整模型39/54已停止；gem5依赖已部署、基础编译推进

确认旧完整模型随用户服务管理器退出而停止，保留39项；新增7B fa256周期减少0.280%。修复SSH退出终止服务，gem5受限编译持续推进，尚无gem5性能结果。[现场证据、修复与边界](docs/change-log/2026-11-10-gem5-build-and-full-stop.md)

## 2026-11-09 — gem5扩展评估：独立仓库、版本锁与32B对照准备

已创建私有pim-gemv-gem5仓库并核验远端提交；14项基线/61项Oracle对照清单及8项检查通过。明确SE/FS与TLB/PTW差异；服务器缺SCons/m4，移植及正式仿真尚未执行。[方案、验收与发布](docs/change-log/2026-11-09-gem5-extension-assessment.md)

## 2026-11-09 — 五级页表168/168完成；完整模型38/54，32B保持61/66

五级17:28正常结束，两模型各84项，退出与完整配对回执已核实。新增全相联TLB结果含7B轻微回退，保留负收益。[最终五级结果与现场证据](docs/change-log/2026-11-09-pt5-complete-full-progress.md)

## 2026-11-09 — 四路线下午结果：32B 61/66截止收尾，全模型35/54，五级162/168

32B在原截止附近退出，1项失败、4项未启动；五级进入最后一组，全模型继续。新增TLB容量结果与共同窗口Oracle范围。[结果、退出证据与边界](docs/change-log/2026-11-09-four-route-afternoon-results.md)

## 2026-11-09 — 四路线性能阶段结果：Oracle 58/66，完整模型32/54，五级142/168

按同布局配对周期整理；六Oracle比较仅取全部完成的共同窗口，新增完整模型TLB容量与并发结果，明确Oracle和全模型边界。[性能结果与来源](docs/change-log/2026-11-09-four-route-results.md)

## 2026-11-09 — 四路线早间进展：基线14/14，Oracle57/66，全模型32/54，五级141/168

09:19三路CPU持续推进、无新增失败；较昨晚新增17+6+57项通过。Oracle仍按今日11:42原截止执行。[正式验收与现场核验](docs/change-log/2026-11-09-four-route-morning-progress.md)

## 2026-11-08 — 四路线晚间进展：基线14/14，Oracle40/66，全模型26/54，五级84/168

22:49现场核验三模拟器CPU持续推进，无新增失败；五级warm1全部通过、warm4开始。冻结定义、资源和期限不变。[进展与正式验收](docs/change-log/2026-11-08-four-route-evening-progress.md)

## 2026-11-08 — 四路线r2已运行：三路并行，保留五级2项

改用经探针验证的用户级systemd服务，无需sudo；真实三模拟器CPU推进及32B输入发送已核实。待跑1+45+33+166，现五级累计3/168；保留所有通过项，原资源与已启动窗口截止不变。[启动与核验](docs/change-log/2026-11-08-four-route-user-services-running.md)

## 2026-11-08 — 四路线启动故障收尾：五级2/168，其余无新正式项

收集器缺少bundle导入路径导致管理进程退出，32B等发送器超时；三服务均已停止。已修复并通过真实导入检查，保留2项和失败证据，不自动重跑。[故障与修复](docs/change-log/2026-11-08-four-route-startup-failure.md)

## 2026-11-08 — 四路线接续准备：1+45+33+168项，等待本人认证

保留13/14、21/66和21/54；三模拟器槽位，原资源和Oracle/五级绝对截止不变。五级同SHA重建及门禁通过；修复临时目录会话退出丢失，正式尚未启动。[准备、验证与认证入口](docs/change-log/2026-11-08-four-route-resume.md)

## 2026-11-08 — GEMV/PIM精简迁移包：新窗口只读接管

新增短接续文字、21项结果简表、当前终态及独立五级任务待核说明、小文件归档清单与SHA256；保留旧交接，不启动实验或监测、不归档聊天。[交接与校验](docs/change-log/2026-11-08-gemv-compact-handoff.md) · [新窗口入口](reports/handoff-20261108-gemv/NEW_CHAT_PROMPT.txt)

## 2026-11-08 — 监测上下文精简：固定规则、短状态和按需证据

把重复长心跳整理为文件引用模板，每轮先读短状态，仅展开变化对应证据；固定规则按版本读取，保留完整身份/资源/验收边界。当前32B已关闭，未重新启用监测或实验。[设计与验证](docs/change-log/2026-11-08-monitor-context-brief.md)

## 2026-11-08 — 32B六种Oracle传输失败收尾，保留21/66

第53层PWC新增验收，周期减少0.037667%；下一项PTE L1D输入EOF、同一case重连超时，11月7日18:43自动停止。两端工作进程/服务/端口退出已核实，25,311资源样本无违规。1项失败、44项未启动，不自动重试。[结果、故障与退出](docs/change-log/2026-11-08-qwen32b-oracle-transport-failure-close.md)

## 2026-11-07 — 32B Oracle累计20/66：第32层六项齐全，第53层两项通过

第32层PTE L2/LLC分别减少5.474743%/3.483495%周期；第53层L1/STLB减少6.729546%/6.560547%。四项已有audit和两端证据复核通过，同64GiB各自ROI配对，第53层PWC继续运行。[结果与验收](docs/change-log/2026-11-07-qwen32b-twenty-oracles-accepted.md)

## 2026-11-07 — 32B Oracle累计16/66：第32层四项通过

第32层warm1的L1/STLB/PWC/PTE L1D分别减少6.695110%/6.539875%/0.029652%/6.062076%周期，同64GiB、各自ROI baseline配对。四项已有audit和两端证据复核通过，PTE L2继续运行。[结果与验收](docs/change-log/2026-11-07-qwen32b-sixteen-oracles-accepted.md)

## 2026-11-07 — 32B Oracle累计12/66：第1层与第11层warm1六项均齐全

第11层新增PTE L1D/L2/LLC分别为27,759,602/27,929,523/28,527,883周期，相对同64GiB baseline减少6.088369%/5.513521%/3.489249%。三项已有独立验收和两端摘要通过，当前第32层L1继续运行。[结果与验收](docs/change-log/2026-11-07-qwen32b-twelve-oracles-accepted.md)

## 2026-11-07 — 32B Oracle累计9/66：第1层六项齐全，第11层前三项通过

每小时监测复核四项新增完整ROI结果：第1层PTE LLC周期减少3.521199%；第11层L1/STLB/PWC分别减少6.721760%/6.538150%/0.039060%。同64GiB、各自baseline配对，不能相加或外推全模型；第11层PTE L1D继续运行。[结果与验收](docs/change-log/2026-11-07-qwen32b-nine-oracles-accepted.md)

## 2026-11-07 — 32B第五项Oracle验收：第1层PTE L2，周期减少5.29%

同64GiB布局layer-001-warm1的PTE L2 Oracle为28,075,560周期，较baseline减少1,568,119（5.289893%），累计5/66。已有audit、两端摘要和1557资源样本通过复核；PTE LLC项按原队列运行。[结果与边界](docs/change-log/2026-11-07-qwen32b-fifth-oracle-accepted.md)

## 2026-11-07 — 32B第四项Oracle验收：第1层PTE L1D，周期减少5.76%

同64GiB布局layer-001-warm1的PTE L1D Oracle为27,935,326周期，较baseline减少1,708,353（5.762959%），累计4/66。已有audit、两端摘要和1545资源样本通过复核；PTE L2项按原队列运行。[结果与边界](docs/change-log/2026-11-07-qwen32b-fourth-oracle-accepted.md)

## 2026-11-07 — 32B第三项Oracle验收：第1层PWC，周期减少0.0117%

同64GiB布局layer-001-warm1的PWC Oracle为29,640,207周期，较baseline减少3,472（0.011712%），累计3/66。已有audit、两端摘要和1655资源样本通过复核；PTE L1D项按原队列运行，资源与截止不变。[结果与边界](docs/change-log/2026-11-07-qwen32b-third-oracle-accepted.md)

## 2026-11-07 — 32B第二项Oracle验收：第1层STLB，周期减少5.93%

同64GiB布局layer-001-warm1的STLB Oracle为27,886,594周期，较baseline减少5.927351%，累计2/66。已有audit及完整统计/资源通过复核，PWC项按原队列运行，截止不变。[结果与边界](docs/change-log/2026-11-07-qwen32b-second-oracle-accepted.md)

## 2026-11-07 — 32B首项Oracle验收：第1层L1，周期减少6.07%

同64GiB布局的layer-001-warm1正式L1 Oracle通过独立验收，29,643,679→27,843,622周期，累计1/66；PIM独立walk降至0，完整统计和资源证据保留。同窗口STLB Oracle运行中，原截止不变。[结果、验收及边界](docs/change-log/2026-11-07-qwen32b-first-oracle-accepted.md)

## 2026-11-07 — 32B六种Oracle已启动，六组小门禁通过

本人认证后同一48小时服务启动；修正启动后只读查询的NUL转义，六组stock/observer门禁通过，首项L1 Oracle已首次派发，仍0/66。身份、资源和失败证据保留，不重启或重跑。[启动、修复及核验](docs/change-log/2026-11-07-qwen32b-six-oracles-running.md) · [实时报告](reports/qwen32b-oracle-20261107/REPORT.md)

## 2026-11-07 — 32B六种Oracle准备完成，预计30–36小时

用户确认六种Oracle；11项已有PIM基线对应66项新配对，仍同64GiB布局。现场28物理核但内存只支持原32GiB保留线下1路；断线去重和逐项归档已验证，尚未启动、等待本人认证。[范围、资源和验证](docs/change-log/2026-11-07-qwen32b-six-oracles-prepared.md) · [本轮报告](reports/qwen32b-oracle-20261107/REPORT.md)

## 2026-11-06 — 32B传输失败已收尾，两端退出，仍13/14

原控制器16:18检测输入帧EOF并自行停止模拟器；两端工作进程及17740连接退出，2780资源样本无违规。没有新增正式结果或自动重试，先前停止确认已无必要。[最终证据与边界](docs/change-log/2026-11-06-qwen32b-transport-failure-close.md)

## 2026-11-06 — 继承聊天接管32B，发送连接重置，待服务器退出

唯一十分钟监测已迁至继承聊天。16:02发送器BrokenPipe/SSH255；服务器仍为原身份、模拟器等待输入，无正式结果，仍13/14。资源样本无违规；终止残留被自动审批拒绝，待用户确认或原17:31:55截止。[接管、证据及边界](docs/change-log/2026-11-06-qwen32b-takeover-transport-failure.md)

## 2026-11-06 — 32B最后一项已首次派发，截止17:31:55

本人认证后同一系统服务已启动；修正新session目录导致的发送器导入错误并保留现场，无输入/模拟器时完成修正，服务和窗口未重启。完整两端身份及实际memfd核验通过，当前13/14，待最终验收。[启动、修正与边界](docs/change-log/2026-11-06-qwen32b-finalcase-running.md)

## 2026-11-06 — GEMV/PIM两条实验路线迁移交接

32B为13/14，侧边1.7B/7B完整模型为21/54且已停止。汇总现有GitHub路径与最新现场，保存新聊天接续文字、小文件归档和SHA；保留单层/全模型、数值/时序及布局比较边界。[交接索引](docs/change-log/2026-11-06-gemv-two-track-handoff.md)

## 2026-11-06 — 32B最后一项继续，等待启动内存余量

用户明确继续，仅补head_tail-warm4，13项保留。三次启动准入和认证后复核已准备、离线检查通过；当前45–46GiB可用内存不足50GiB，尚未部署或启动，两小时从新服务实际启动计。[接续与验证](docs/change-log/2026-11-06-qwen32b-final-retry-preparation.md)

## 2026-11-05 — 32B 最后一项补跑窗口收尾，13/14 已验收

七轮 21 次可用内存读数为 40.14–42.60 GiB，均低于建议的 50 GiB。09:39 已过本轮最晚启动时间；输出窗口四层预热无正式结果。[收尾记录](docs/change-log/2026-11-05-qwen32b-final-window-close.md) · [已验收统计](reports/qwen32b-replay-continuation-20261104/FINAL_RESULTS.json)

## 2026-11-05 — 32B 最后一项已启动，整机可用内存触发停止

输出窗口四层预热运行 127 秒后，主机可用内存降到 30.99 GiB，低于原 32 GiB 保留线。两端已退出，仍为 13/14；新增基于 13 项实测峰值的只读调度检查。[本次记录](docs/change-log/2026-11-05-qwen32b-authenticated-start.md) · [报告与触发证据](reports/qwen32b-replay-final-20261105/REPORT.md)

## 2026-11-05 · 完整 1.7B/7B 补测改用 24 GiB，实测 8 路并行

复用三项已验收结果，48 个未启动配置和三个获准各补跑一次的配置进入接续批次。08:23 核验八个模拟器均已加载并推进，整组占用 15.65 GiB，主机可用 42.21 GiB，任务 swap 为 0。[实时报告](reports/llm-full-matrix-20261104/REPORT.md) · [接续与故障记录](docs/change-log/2026-11-05-llm-full-model-24g.md)

## 2026-11-05 — 32B最后一项：等待到期，自动跟进恢复

- 两端核实cont2没有启动正式重放，仍为13/14；唯一缺项head_tail-warm4没有新性能数据。
- 用户已确认恢复本聊天每10分钟跟进，末项完成后删除。[到期核对与后续安排](docs/change-log/2026-11-05-qwen32b-finalcase-expired.md)

## 2026-11-04 — 32B最后一项按新指令接续

- 用户要求“继续实验”，只补head_tail-warm4；原13项及deadline失败保留，使用相同64GiB配置与轨迹，不重采。
- 独立cont2部署和12份小文件/冻结binary SHA核对通过，9项离线准入检查通过；唯一Hidden waiter等待本人sudo认证，尚无新正式结果。
- [范围、资源与接续记录](docs/change-log/2026-11-04-qwen32b-finalcase-continuation.md) · [本轮报告](reports/qwen32b-replay-finalcase-20261104/REPORT.md)

## 2026-11-04 · 1.7B/7B完整模型夜间并行补测

用户确认先补已做整层配置及三种经典预取器默认配置，共54项缺失的完整1+1 decode对照；复用旧完整baseline和已完成Oracle/大页结果。独立8路、合计8GiB上限，源码/配置门禁与逐项本地验收后更新状态。[计划与状态](reports/llm-full-matrix-20261104/PLAN.md) · [本轮记录](docs/change-log/2026-11-04-llm-full-model-overnight.md)

## 2026-11-04 — 32B到期收尾：13/14完整验收，最后一项未完成

- 北京时间21:00原截止触发，head_tail-warm4未完成；服务端与Windows任务进程及监听均退出，触发样本内存/磁盘/swap合规，无8GiB RAM停机。
- 已验收13项的全部统计保留并汇总；失败partial、once、两端退出与资源证据保存，不重采、不补跑、不扩大整模型或数值结论。
- [最终日志与基线表](docs/change-log/2026-11-04-qwen32b-final-deadline-13-of-14.md) · [结果索引](reports/qwen32b-replay-continuation-20261104/FINAL_RESULTS.json)

## 2026-11-04 · 实验汇报PPT简洁学术版

按用户风格选择重新设计19页汇报，采用白底黑灰文字、浅表格与灰蓝图表。全部表格单元和图表数值与旧版一致，92项检查及19页视觉检查通过；实验定义与结果不变。[新版PPT](reports/llm-results-ppt-20261104/academic/README.md) · [改版日志](docs/change-log/2026-11-04-llm-results-ppt-academic.md)

## 2026-11-04 — 32B第十三项验收：第64层warm4，累计13/14

- 第64层完整ROI的29,701,306周期、8,101,377测量指令和476,160 PIM独立通过；243,763条walker、5480行分组、45组直方图及1938份资源样本通过，14,815原始字段/56派生率/27组统计完整导出。
- 同布局warm1对照增加4,861周期（+0.0163690%），仅为预热敏感性；只剩head_tail-warm4运行，21:00最终截止不变。
- [详细日志](docs/change-log/2026-11-04-qwen32b-continuation-fourth-accepted.md)

## 2026-11-04 — 32B第十二项验收：第53层warm4，累计12/14

- 第53层完整ROI的29,582,523周期、8,094,371测量指令和476,160 PIM独立通过；243,773条walker、5480行分组、45组直方图及1921份资源样本通过，14,815原始字段/56派生率/27组统计完整导出。
- 同布局warm1对照增加18,433周期（+0.0623493%），仅为预热敏感性；当前第64层自动运行，剩余2项，21:00最终截止不变。
- [详细日志](docs/change-log/2026-11-04-qwen32b-continuation-third-accepted.md)

## 2026-11-04 · PIM实验结果与miss规律汇报PPT

完成19页可编辑汇报：容量、MSHR/walker协同、预取及时性及真实PTE行/2MiB区域miss模式；附录保留全模型、大页、采样失败与科学负收益。33来源、70项交付检查和全部页面视觉检查通过，未运行新性能实验。[PPT与数据](reports/llm-results-ppt-20261104/README.md) · [本轮日志](docs/change-log/2026-11-04-llm-results-ppt.md)

## 2026-11-04 · 32B基线第十一项独立验收

第32层4层预热完成29,573,231周期、243,727条walker及全字段导出；比同层1层预热增加0.0565%，仅为预热敏感性。累计11/14，第53层自动继续；21:00截止不变。[验收、指标与边界](docs/change-log/2026-11-04-qwen32b-continuation-second-accepted.md)

## 2026-11-04 · 32B接续首项独立验收，累计10/14

第11层4层预热完整验收：29,571,066周期、243,756条walker、45组直方图与全字段导出。比同层1层预热增加0.0399%，仅表示预热敏感性；第32层自动继续，21:00截止不变。[结果、摘要与边界](docs/change-log/2026-11-04-qwen32b-continuation-first-accepted.md)

## 2026-11-04 · 32B剩余五项接续已启动并核验

18:29用户认证后，原唯一助手自动接续第11层/4层预热；新系统服务实际身份、资源、模拟器memfd及11份小文件SHA独立核验通过。原9项保留，当前仍9/14，21:00截止不变；原空cmdline时点证据保留并以实际完整身份补证。[启动、核验与边界](docs/change-log/2026-11-04-qwen32b-replay-continuation-running.md)

## 2026-11-04 · 32B原截止已退出，剩余五项接续待认证

原17:32截止触发并保存真实partial、失败及两端退出，9项结果保留；修正约0.31秒跨主机时钟差导致的接续准入误拒绝，25项离线检查通过。原定剩余5项已独立部署核SHA，唯一Hidden助手等待本人sudo认证，21:00最终截止不变。[退出、修正与接续记录](docs/change-log/2026-11-04-qwen32b-replay-continuation-start.md)

## 2026-11-04 · 仅扩大walker数量的后台消融

2/2完整层＋3短窗已独立验收：仅walker4→16，两模型周期均精确不变，实际峰值仍4。两级MSHR各4限制了进入的遍历请求；48小文件SHA、187份资源及两端退出核验通过。[结果与边界](reports/llm-walker-only/REPORT.md) · [本轮日志](docs/change-log/2026-11-04-llm-walker-only.md)

## 2026-11-04 · 32B 原截止后的基线接续程序已准备

22项离线检查通过；现场正确拒绝原任务仍运行时提前接续。仅准备本地脚本，未部署/启动新服务；17:32后核验退出并排除已完成项，21:00固定截止及全部性能定义不变。[准入、来源与边界](docs/change-log/2026-11-04-qwen32b-replay-continuation-preparation.md)

## 2026-11-04 · 32B 基线重放已独立验收9/14项

全部7项1层预热、入口及第1层4层预热已完成，第11层4层预热自动继续。第9项29,554,000周期、243,746条walker及2434资源样本独立核验通过；第1层预热对照差-0.3025%，仅表示预热敏感性。[逐项结果及边界](docs/change-log/2026-11-04-qwen32b-baseline-progress.md)

## 2026-11-04 · 32B 第1项基线重放独立验收通过

14:16第1层/1层预热完成，29,643,679测量周期；14,815原始字段、56派生比率、45组直方图及243,746条walker事件完成独立核对。第2项自动继续，仍为原14项及21:00授权范围；记录观察覆盖缺口，不推出整模型或优化结论。[首项结果、证据及边界](docs/change-log/2026-11-04-qwen32b-first-replay-accepted.md)

## 2026-11-04 · 32B 64 GiB 新基线性能重放启动

用户批准仅将模拟容量改为64GiB；16K真实短窗统计开关原始输出逐字节一致。13:53首项启动，固定7窗口×1/4层预热共14个baseline。实测整组约6小时，已授权未完成项接续至21:00；现有进程仍保留17:32硬截止，完成项不重跑。尚无正式性能结论。[来源、门禁与启动记录](docs/change-log/2026-11-04-qwen32b-replay-start.md)

## 2026-11-04 · 翻译队列、walker及页表访问并行度诊断

14/14完整层＋8短窗验收。STLB槽位扩容只搬迁排队；配合walker16省5.086%/7.492%周期，再扩大PTE并发槽省5.305%/8.127%。67,780,608次请求分段、218小文件SHA、3,324资源样本及无残留核验通过；不外推完整模型。[完整结果](reports/llm-translation-queues/REPORT.md) · [运行与失败日志](docs/change-log/2026-11-04-llm-translation-queues.md)

## 2026-11-04 · 澄清关键翻译等待，尚未排除并行性问题

复核已有原始事件：全体独立遍历已有接收至walker、walker至返回两段统计，但尚未与真正限制PIM的最后完成页及资源占用者逐请求关联。追加结论边界，不将新页占比或容量实验解释为排除了并行性，也不宣称翻译是整个模型最大耗时；未启动新实验。[核对与说明](docs/change-log/2026-11-04-llm-critical-translation-clarification.md)

## 2026-11-04 · 32B 性能重放统计清单与完整计数导出

参考侧边 1.7B/7B 实验，记录 27 组统计和验收要求，区分现成输出、待接入观察项与独立配对。11 项检查通过，离线保留已有结果 14,815 个原始项和 56 项派生比率；未启动 32B 性能重放。[指标口径与验证](docs/change-log/2026-11-04-qwen32b-replay-metrics.md)

## 2026-11-04 · 完整第 5 层 TLB 分组冲突与遍历时序对照

8/8正式项和5项短窗独立验收，最高5路并行，正式回放约13.5分钟。64项全相联分别省0.122%/−0.054%周期；256项省0.804%/0.348%，STLB XOR收益几乎为0。首次权重页占独立权重遍历99.988%/99.996%，保留负值和几何枚举2/3页差异。119小文件SHA、1,305份资源样本及无残留核验通过。[结果与原因](reports/llm-tlb-conflict-burst/REPORT.md) · [修改、故障及验收日志](docs/change-log/2026-11-04-llm-tlb-conflict-burst.md)

## 2026-11-04 · 32B 真实轨迹输入完整性验收通过

11:07 唯一采集正常退出，3,716,156,622 字节/28 块收齐。修正验收脚本与固定记录格式不符的问题并保留两次程序错误；15 项测试后，同一输入于11:34通过223,761,347条记录、132控制帧、连续窗口、唯一tile、SHA/CRC/EOF及清单核验。两端任务进程已退出；没有数值认证或性能结论。[数据、修复与结论边界](docs/change-log/2026-11-04-qwen32b-capture-complete-audit-schema.md)

## 2026-11-04 · 新 8 小时 32B 采集窗口：服务内传输验证后真实采集已启动

用户授权先排障再采集，17:32 截止。传输并入采集服务，8 项 Linux 测试、12 项 Windows 检查和真实 SSH 小传输通过，11 份部署摘要已核对；09:50:11 真实采集启动，两端身份已核验。任务与 Windows 接收均无固定 RAM 配额，尚无完整轨迹结论。[修改、边界及本轮证据](docs/change-log/2026-11-04-qwen32b-service-transport.md)

10:48–10:49 已观察到真实采集窗口、预热 decode 和 GEMV 调用标记；10:53 Windows 已收到 838,350,871 字节压缩数据，原进程无交换或新失败，仍待完整轨迹及验收。

## 2026-11-04 · 修复 32B 交换检查漏存触发样本的问题

核对旧采集两端均未运行。新增停止前不可覆盖的完整触发回执，记录服务与外部传输进程的交换字节数；4 项小测试通过，原代码在丢失触发样本的回归测试中失败。只修采集诊断，尚无 32B 可重放轨迹。[修正、测试和未完成事项](docs/change-log/2026-11-04-qwen32b-guard-trigger-evidence.md)

## 2026-11-03 · 32B 采集运行 55 分 39 秒后因交换空间检查停止，轨迹为空

任务 RSS 加预留实测最高 15.57 GiB；20:05:09 服务器触发禁止交换的检查，现场整机仍有 54.92 GiB 可用。Windows 收到的 20 字节 gzip 解压为 0 字节；无可重放输入，两端已退出。[停止原因、证据边界与收尾](docs/change-log/2026-11-03-qwen32b-swap-stop.md)

## 2026-11-03 · 解除服务器任务内存配额，32B 真实轨迹采集已启动

19:09:31 启动真实解码，Windows 接收器已握手。19:12 现场核实服务无固定 RAM 配额、任务 RSS 仅记录、整机约有 54.47 GiB 可用；当时尚无首帧或时序结果。[更正和启动证据](docs/change-log/2026-11-03-qwen32b-server-ram.md)

## 2026-11-03 · 32B 采集触发服务器 8 GiB 任务限额

17:18:56 服务器终止实际采集。Windows 正常收尾，唯一 20 字节分块解压为空，本轮没有 32B 时序输入。八份新证据的摘要和两端退出状态已核验。[故障和收尾记录](docs/change-log/2026-11-03-qwen32b-windows-trace-server-rss.md)

## 2026-11-03 · 32B 真实采集启动，Windows 接收器已连接

16:53:34 服务器启动实际解码。16:55 核对两端进程、采集参数和唯一请求时，Windows 已握手，尚待首帧。[启动记录与实测现场](docs/change-log/2026-11-03-qwen32b-windows-trace-started.md)

## 2026-11-03 · 32B 选中窗口轨迹流式写入 Windows

本次接收器解除固定 RAM 停机条件。12 项回归通过，服务器预检和九份部署文件 SHA 已核对。16:30 等待终端 sudo 认证。[部署记录与启动入口](docs/change-log/2026-11-03-qwen32b-windows-trace.md)

## 2026-11-03 · 完整 1.7B、7B 的配对大页与 STLB 提前放回

完整 decode 和第 5 层共 12/12 项已独立验收。1.7B / 7B 改用 2 MiB 页分别加速 1.0812× / 1.1038×；4 KiB 下提前放回分别省 0.8932% / 0.2701% 周期，2 MiB 下均省 0 周期。7B 完整 4 KiB 保留全部原始遍历，另增 648 次向量遍历。[实验结果](reports/llm-paired-pages/RESULTS.md) · [运行日志](docs/change-log/2026-11-03-llm-paired-pages.md)

## 2026-11-03 · 32B 时序输入采集在首帧前结束

采集实际运行 25 分 32 秒。15:50:27 Windows 可用内存降至 7.83 GiB，触发接收端 8 GiB 下限。已核对两端退出，收到 0 帧，本轮没有 32B 轨迹或地址翻译周期结果。[终止记录和回执](docs/change-log/2026-11-03-qwen32b-timing-input-memory-stop.md)

## 2026-11-03 · 完整第 5 层 STLB 驻留页提前放回 L1 与单页拖尾

保留原始 PIM 页表遍历，1.7B / 7B 整层节省 0.785% / 0.339%；逐指令翻译中位数从 129 / 109 降到 10 周期。基线仅 3.68% / 2.41% 的指令被最后一页单独占去至少一半翻译时间。[实测结果和独立核验](docs/change-log/2026-11-03-llm-layer5-stlb-promotion.md)

## 2026-11-03 · 已接入现有 32B 采集服务

15:22 系统服务已启动，再次调用旧入口触发一次性保护。15:24:55 已通过同一服务启动真实采集，修正了 Windows 启动入口。轨迹完整性待收齐后验收。[启动现场和验证](docs/change-log/2026-11-03-qwen32b-timing-input-attach.md)

## 2026-11-03 · 32B 真实时序输入单次采集已部署

已核对模型身份、九份部署文件和资源限制。15:16 系统服务等待管理员终端认证；采集请求尚未写入。[运行记录及启动命令](docs/change-log/2026-11-03-qwen32b-timing-input-deployment.md)

## 2026-11-03 · 32B 抽象 PIM 改为按指令和地址验收

新配置跳过独立 CPU 数值参考。五种 GEMV 形状各跑一次，共核对 1,067,520 个块；真实 32B 混合轨迹和周期仍未取得。[实验与复现](docs/change-log/2026-11-03-qwen32b-abstract-timing-input.md)

## 2026-11-03 · LLM 第 5 层基线的 TLB 驱逐后再访

两个模型的权重页 L1 驱逐后约 97% 又被 PIM 请求；STLB 权重页驱逐后，1.7B 的 31,277 次仅再访 2 次，7B 的 112,320 次仅再访 1 次。7B 的 96 次 STLB 向量页驱逐则全部再访。[观测方法、逐项结果和真实页号例子](docs/change-log/2026-11-03-llm-layer5-eviction.md)

## 2026-11-03 · 32B 首条采样终止，CPU 参考已验收

北京时间 13:30，Windows 可用物理内存低于接收器的 8 GiB 下限。所选数据流收到 0 帧，两端均已退出，本轮没有取得首条输入或 32B 数值结果。[终止记录与回执](docs/change-log/2026-11-03-qwen32b-capture-receiver-memory-closeout.md)

## 2026-11-03 · 用两个输出读懂 x86-64 PIM GEMV 内循环

用 64×64 手算例子把两条 PIM 标记、两轮部分和和最终写回连起来。源码解释器核对了四次 tile 访问和全部 64 个输出。[图与验证记录](docs/change-log/2026-11-03-pim-gemv-x86-worked-example.md)

## 2026-11-03 · PIM GEMV 内循环的 x86-64 汇编与地址图

依据冻结二进制核对两个 PIM 标记位置，展示同轮槽间地址差和跨轮 64 字节步长。[示意图与来源](docs/change-log/2026-11-03-pim-gemv-x86-loop-figure.md)

## 2026-11-03 · 32B CPU 参考验收通过，首条采样已启动

110.09 秒完成 CPU 参考，三行共 456,192 个有限输出，资源样本最高 6.03 GiB。北京时间 12:42 启动首条采样。[实验记录](docs/change-log/2026-11-03-qwen32b-reference-accepted-first-capture.md)

## 2026-11-03 · 两个 LLM 的完整第 5 层及七单元 TLB 扩容

两个模型完整第 5 层的十二项扩容均已验收。L1 翻倍分别省 0.7547% 和 0.3452% 周期，单独扩 STLB 均未加速。7B 复用历史基线，两路并行。用户先审阅整层结果，再选七单元配置。[逐项结果](reports/llm-seven-tlb-capacity/LAYER5.md) · [实验日志](docs/change-log/2026-11-03-llm-seven-tlb-capacity.md)

## 2026-11-03 · 32B 参考与首条采样获准新开 8 小时

复用已验收的模型，新服务部署和预检通过。北京时间 20:23 截止，12:28 核实时等待终端认证。[本轮启动记录](docs/change-log/2026-11-03-qwen32b-rss-round2.md)

## 2026-11-03 · 32B CPU 参考超限后的离线排查

复核了 16 个定期样本与失败快照。新增只读工具区分模型映射页和匿名内存，三组离线测试通过。原始 32B 峰值的组成仍待实测。[诊断记录](docs/change-log/2026-11-03-qwen32b-reference-memory-probe.md)

## 2026-11-03 · LLM 的 L1 TLB、STLB 扩容与单配置回放耗时

28 项短窗回放用时合计 5 分 11 秒。7B 两短窗中 L1 从 64 增至 128 项分别省 0.342%/0.772% 周期，单独将 STLB 扩到 4 倍均无收益。历史完整 baseline 的 1.7B/7B 实耗约 54 分钟/2 小时 44 分钟。[报告](reports/qwen-layer5-tlb-capacity/REPORT.md) · [实验日志](docs/change-log/2026-11-03-qwen-layer5-tlb-capacity.md)

## 2026-11-03 · 经典预取器的 LLM 页翻译短窗对照

PC 步长、Markov 和 GHB 完成 36 个配置及 2 个等价对照。16 槽时，普通步长和 GHB 在 7B 两个窗口各省约 0.46%/0.49% 周期，在 1.7B 前段均省 1.53%；Markov 在三者中均无及时使用。保留全部负值和 4 槽例外。[报告](reports/qwen-layer5-classics/REPORT.md) · [实验日志](docs/change-log/2026-11-03-qwen-layer5-classic-prefetch.md)

## 2026-11-03 · 32B 实验到期，模型已验收，首条采样未完成

原 24 小时已结束。CPU 参考触发服务器内存上限，截止后复核两端无本任务进程。[最终记录](docs/change-log/2026-11-03-qwen32b-deadline-closeout.md)

## 2026-11-03 · 32B 模型传输验收完成，CPU 参考超出常驻内存上限

服务器收齐 65.54 GB，整文件及全部 771 个张量已核对。CPU 参考因常驻内存加预留达到 8.31 GiB 停止，首条采样未启动。[实验日志与资源快照](docs/change-log/2026-11-03-qwen32b-transfer-complete-reference-rss.md)

## 2026-11-03 · 32B 模型按 6.5/6 GiB 续传

仅调整 Windows 发送器的可用内存门槛。已核验服务器从 43.47 GB 原断点继续写入。[实验日志](docs/change-log/2026-11-03-qwen32b-upload-memory-65-6.md)

## 2026-11-03 · 32B 续传接收服务就绪，43.47 GB 断点两端校验一致

管理员验证已完成。服务器等待补传 22.06 GB，Windows 可用内存尚未达到续传门槛。[现场与验收记录](docs/change-log/2026-11-03-qwen32b-receiver-ready.md)

## 2026-11-03 · 32B 续传助手等待时触发 8 GiB 内存保护

服务器保留 43.47 GB 断点，本轮尚未补写。系统接收服务完成终端验证并就绪后，再按原限额接续发送助手。[实验日志](docs/change-log/2026-11-03-qwen32b-resume-uploader-memory-stop.md)

## 2026-11-02 · 层 5 翻译预取：步长预测、提前量与共享槽位

八种启用策略完成 108 个短窗对照。需求查表触发、向前推四次的策略在完整 7B 第 5 层分别减少 1.18%、1.33%、1.33% 周期（L1 MSHR 4/16/1088）。保留变慢配置和实际发出/及时/冗余计数。[报告](reports/qwen-layer5-prefetch/REPORT.md) · [实验日志](docs/change-log/2026-11-02-layer5-translation-prefetch.md)

## 2026-11-02 · 32B 断点续传获准，本地前缀已校验

服务器准备就绪，需一次终端身份验证；将从 43.47 GB 处补传，不重启旧服务或模型。[实验日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md) · [本地前缀回执](reports/qwen32b-capture-20261102/resume1-local-prefix.json)

## 2026-11-02 · 32B 上传中断，原接收服务退出

服务器保留 43.47 / 65.54 GB，原服务随用户管理器退出，普通续传条件已不满足。模型参考和采样尚未开始。[现场及恢复条件](reports/qwen32b-capture-20261102/upload-interruption-20261102-1300.json) · [实验日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)

## 2026-11-02 · 32B 官方权重与 771 个张量头部验收完成，开始上传服务器

17 个分片共 65.53 GB 已校验，BF16 GGUF 转换完成。修复写头部验收回执时读取文件长度的异常后，已核验服务器正在接收同一模型。[实验日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md) · [服务器回执](reports/qwen32b-capture-20261102/model-upload-server-audit-20261102-1204.json)

## 2026-11-02 · 32B 第 16 分片恢复下载

北京时间 19:48，内存连续三次达到恢复线。已核验三名助手的身份及下载断点增长，15/17 个官方分片已校验。[现场回执](reports/qwen32b-capture-20261102/resume-process-check-20261102-1147.json) · [实验日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)

## 2026-11-02 · 7B 第 5 层 L1 MSHR 容量与实际 miss 顺序

同一输入及前 1 层预热，16 项相对 4 项从 14,651,900 降至 14,493,093 周期，减少 1.08%；容量 Oracle（1088 项）没有进一步减少周期。实测短窗的下一次矩阵查表页号，用上一跳步长预测命中 292/336。[实验日志](docs/change-log/2026-11-02-qwen7b-layer5-mshr.md)

## 2026-11-02 · 32B 已校验 14/17 分片，等待内存恢复

第三次内存守卫触发，三个准备助手均已退出。第 15 分片保留 3,858,053,807 字节，三次内存检查均低于 8.5 GiB 恢复线。[现场记录](reports/qwen32b-capture-20261102/memory-guard-20261102-0630.json) · [实验日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)

06:39Z 追加。三次内存检查通过后短暂续传，第 15 分片完成。相同守卫在第 16 分片触发，三个助手已退出。已核对 15/17 份官方回执并保留断点。[最新现场](reports/qwen32b-capture-20261102/memory-guard-after-0635-launch.json)

## 2026-11-02 · 32B同一内存波动后再次按原条件恢复，13/17分片已校验

第二次8 GiB内存守卫退出证据已保留；连续三次≥8.5 GiB且本地/服务器无残留后，以新0600隐藏身份继续第14分片断点及等待助手，实际命令/启动时间/CPU2和传输前进核验通过。原24h截止和实验定义保持，转换/模型计算尚未开始。[恢复证据](reports/qwen32b-capture-20261102/memory-recovery-20261102-0600.json)；[日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)。

## 2026-11-02 · 32B内存恢复后接续下载，原截止与守卫保持

连续三次可用内存≥8.5 GiB且本地/服务器无残留，已用新Hidden身份恢复第9分片断点及两个准备助手；8/17官方分片已校验，传输确认前进。旧失败保留，8 GiB运行门槛和原24h截止不变，转换/32B参考/采样尚未开始。[恢复证据](reports/qwen32b-capture-20261102/memory-recovery-20261102-0500.json)；[日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)。

## 2026-11-02 · 32B准备因本地内存守卫等待，8/17分片已校验

Windows可用内存跌破8 GiB，三个准备助手安全退出；现场约7.30 GiB且无本任务残留，第9分片断点保留。转换、32B参考和采样均未开始。监测32b只在内存稳定恢复后继续，原24h截止与8 GiB门槛不变，不影响其他项目。兼容性通过及严格数值失败证据均保留；内容已普通同步GitHub并独立核验6d2cedef。[检查点](reports/qwen32b-capture-20261102/CHECKPOINT.json)；[日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)。

## 2026-11-02 · 32B采集兼容性通过，既有严格数值失败保留

新小模型104,011,941条全流与冻结策略筛选逐字节核对通过；795份资源快照通过，新旧CPU参考及旧native/新capture分别字节一致。严格CPU/native门槛仍失败（最终行3630/49152超限），定位为旧路径已有偏差，未放宽门槛。已启动等待转换后的独立GGUF检查/一次上传/受限CPU参考助手，32B采样及正式时序未启动，原24h截止不变；30分钟接续监测32b已建立。内容e87360ef本地已保存，GitHub远端核验网络失败，未同步。[报告](reports/qwen32b-capture-20261102/REPORT.md)；[日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)。

## 2026-11-02 · 32B采集准备已授权，Pin与限驻留微型gate通过

用户确认24h输入准备/首条采样范围及新增模型存储额度，实际RAM与零swap不放宽。Pin在AS128 GiB和64 GiB虚拟预留下通过；128 MiB合成文件在64 MiB cgroup下全数据校验通过，均非32B模型验收。官方固定版本分片开始顺序下载与SHA校验；转换、采集兼容和数值gate待完成，不启动正式时序矩阵。[检查点](reports/qwen32b-capture-20261102/CHECKPOINT.json)；[日志](docs/change-log/2026-11-02-qwen32b-capture-preparation.md)。

## 2026-11-02 · 32B限驻留加载与在线采样去重方案

形成首选路线：单份磁盘BF16模型、完整VA映射但关闭全文件预取、cgroup限实际内存、全模型执行而只保存样本/连续预热并集。原选层不变，离线并集为25个层区间＋两个head/tail及入口，压缩trace约2.669 GiB仅为外推。提议服务器模型及工具64 GiB、磁盘保留32 GiB、采集AS候选128 GiB、本地模型准备136 GiB；实际RAM8 GiB/系统余量32 GiB/swap0保持，新增额度未批准。已形成改动点、转换/Pin/数值/流式校验gate及24h准备采集预算，不启动正式实验。内容提交9e867045，普通push网络失败，本地已保存、GitHub未同步。[方案](reports/qwen32b-capture-solution-20261102/SOLUTION.md)；[日志](docs/change-log/2026-11-02-qwen32b-capture-solution.md)。

## 2026-11-02 · 32B混合trace来源确定，当前采集资源不准入

核验官方Qwen2.5-32B-Instruct固定版本、17分片公开标识及既有6项采集工具SHA，形成可追溯生成路线；尚无已验收32B混合trace。BF16载荷61.0275 GiB，现有完整映射不满足AS12 GiB，RSS8 GiB限驻留未实现；现场MemAvailable约46 GiB、磁盘99.91 GiB，模型缺失且服务器新增持久文件上限为0。完整trace约12.42 GiB仅为外推，在线筛选尚未实现。准入结论DO_NOT_LAUNCH；未下载权重、启动实验或提高限额，保留旧校准失败。内容已本地提交2fb0f217；普通push及独立远端核验均网络失败，本地已保存、GitHub未同步。[报告](reports/qwen32b-capture-readiness-20261102/REPORT.md)；[日志](docs/change-log/2026-11-02-qwen32b-capture-readiness.md)。

## 2026-11-01 · Stage541最终结果与日志同步完成

21:30普通push已将最终报告、120正式＋2gate证据及此前积压日志同步至GitHub，独立ls-remote精确核验20c367072b02bb68cf99407859122759675a01bf。21:31再次确认服务器与本地均无任务进程残留。保留7B两种预热的预取收益/中性校准失败；当前只需发布收尾回执并按授权删除监测，不再启动实验。[日志](docs/change-log/2026-11-01-stage541-final-calibration.md)；[最终报告](reports/stage541-layer-sampling/FINAL_REPORT.md)。

21:34收尾：发布回执及无残留证据也已普通同步并精确核验e039a8dc4c49fe01de07b5477ba30f2ffc5579d1；应用工具确认stage541-7b监测已删除，配置文件不存在。计算、验收、最终报告、发布及监测删除均完成；聊天保留，历史失败不删改。

## 2026-11-01 · Stage541全120项完成，最终校准保留7B预取失败

20:49:01全部120正式＋2gate完成，21:00后独立复核1220个小文件SHA、20,355份资源及244个退出身份，无计算/收集残留。1.7B全部校准通过；7B两Oracle通过，前1/4层预取收益误差+0.095927/+0.088763个百分点，均超0.05门槛且未保持中性分类。最终报告、原始加权计数和失败证据已保存，不改定义或重跑。累计运行约34.12h，未重置72h预算；仅余发布同步收尾。[日志](docs/change-log/2026-11-01-stage541-final-calibration.md)；[最终报告](reports/stage541-layer-sampling/FINAL_REPORT.md)。

## 2026-11-01 · Stage541前4层双Oracle校准通过，余最后1项

20:30运行验收119/120正式＋2gate，7B59/60；head_tail前4层L1/STLB完成。七单元原始计数独立加权后周期405,935,007/407,009,002，误差−0.017511%/−0.020301%，收益9.557304%/9.318017%，收益误差+0.050561/+0.053227个百分点，均在各自0.5个百分点门槛内。前1层预取收益/中性校准失败保留；最后前4层预取正常推进，未改定义或重跑。[日志](docs/change-log/2026-11-01-stage541-qwen7b-w4-oracle-calibration.md)。

## 2026-11-01 · Stage541前1层预取校准未通过，继续原剩余3项

20:00运行验收117/120正式＋2gate，7B57/60。head_tail前1层预取和前4层baseline完成；前1层七单元四配置齐全。预取加权收益0.152903%，完整参考0.056976%，误差+0.095927个百分点超过0.05门槛，且未保持完整参考的中性分类；周期误差−0.029997%仍通过。独立原始计数复算确认，保留失败，不改定义或重跑。前4层baseline周期/MPKI/walk校准通过，原队列继续余3项，CPU2/6与零swap正常。[日志](docs/change-log/2026-11-01-stage541-qwen7b-w1-calibration-stride-failure.md)。

## 2026-11-01 · Stage541末层齐全与7B前三项加权校准

19:31复核115/120正式＋2gate，7B55/60；末层前4层预取完成，head_tail前1层baseline/L1/STLB为37,354,805/33,534,067/33,670,150周期。七单元前三配置齐全后独立加权，周期误差为+0.066047%/+0.030961%/+0.024034%，Oracle收益误差+0.031730/+0.038096个百分点，已评估门槛通过；仍待预取及前4层五项，不能视为7B最终校准完成。50个新配对小文件SHA、663份资源、10个旧子进程身份和原始计数复核通过，原定义、CPU2/6及零swap保持。[日志](docs/change-log/2026-11-01-stage541-qwen7b-head-tail-partial-calibration.md)。

## 2026-11-01 · Stage541末层前4层双Oracle配对完成

19:00复核111/120正式＋2gate，7B51/60；末层前4层L1/STLB为13,462,183/13,504,600周期，相对自身14,764,578 baseline减少8.821078%/8.533789%。30个小文件SHA、488份资源及6个旧子进程身份通过，已接续步长预取，CPU2/6及零swap正常；原定义/预算不变，剩9项，七单元仍未齐。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer028-w4-oracles.md)。

## 2026-11-01 · Stage541末层前1层四配置及前4层baseline完成

18:30复核109/120正式＋2gate，7B49/60；末层前1层预取14,723,201周期，相对自身baseline减少0.275470%，四配置齐全。前4层baseline14,764,578周期完成并接续L1。30个小文件SHA、318份资源及6个旧子进程身份通过，CPU2/6、零swap和预算正常；剩11项，尚无7B整体加权误差。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer028-w1-complete.md)。

## 2026-11-01 · Stage541第23层齐全与末层双Oracle完成

18:00复核107/120正式＋2gate，7B47/60；第23层前4层预取周期减少0.219970%，两种预热八项齐全。第28层前1层baseline/L1/STLB为14,763,871/13,464,231/13,505,083周期，Oracle减少8.802840%/8.526138%。50个小文件SHA、554份资源和10个旧子进程身份通过，末层新样本归档回执匹配，正在步长预取；零swap、原定义与预算保持，剩13项。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer023-complete-layer028.md)。

## 2026-11-01 · Stage541第23层前4层双Oracle配对完成

17:30复核103/120正式＋2gate，7B43/60；新增L1/STLB为13,239,184/13,272,613周期，相对同条件14,632,894 baseline减少9.524500%/9.296049%。30个小文件SHA、483份资源及6个旧子进程身份通过，已自动进入步长预取，CPU2/6及零swap正常；定义/预算未改，剩17项，尚无7B整体采样误差。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer023-w4-oracles.md)。

## 2026-11-01 · Stage541第23层前1层四配置及前4层baseline完成

17:01复核101/120正式＋2gate，7B41/60；第23层前1层L1/STLB/预取相对自身baseline周期减少9.519674%/9.306024%/0.222691%。前4层baseline14,632,894周期已完成并接续L1。50个小文件SHA、431份资源及10个旧子进程身份通过；实际身份、CPU2/6与零swap正常，定义/预算不变，仍待七单元最终校准。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer023-w1-complete.md)。

## 2026-11-01 · Stage541第14层两种预热齐全并进入第23层

16:30复核97/120正式＋2gate，7B37/60；第14层前4层STLB/预取为13,273,995/14,649,213周期，相对自身baseline减少9.335125%/−0.057975%，两种预热八项齐全，负值保留。第23层前1层baseline14,633,736周期已完成并接续L1。40个小文件SHA、585份资源和8个旧子进程身份通过；第23层新样本归档回执匹配，资源与零swap正常，定义不变，未给7B整体采样误差。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer014-complete-layer023.md)。

## 2026-11-01 · Stage541第14层前4层L1配对完成

16:00复核94/120正式＋2gate，7B34/60；新增baseline/L1为14,640,725/13,242,379周期，L1相对自身baseline减少9.551071%。20个小文件SHA、321份资源与4个旧子进程身份通过，已自动接续STLB，实际身份/CPU2/6/零swap正常；未改定义或重跑，尚无7B整体采样误差。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer014-w4-l1.md)。

## 2026-11-01 · Stage541第14层前1层预热四配置完成

15:30复核92/120正式＋2gate，7B32/60；第5层前4层预取周期减少0.235260%，第14层前1层L1/STLB/预取相对自身baseline为9.564532%/9.343677%/−0.048853%，负值保留。60个来源小文件SHA、612份资源及12个旧子进程身份通过，两层新样本归档回执保留；已自动进入第14层前4层baseline，模型/预算/串行调度不变，尚无7B整体采样误差。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer014-w1-complete.md)。

## 2026-11-01 · Stage541第5层前4层STLB配对完成

15:00复核87/120正式＋2gate，7B27/60。新增STLB为13,274,269周期，相对同条件14,651,442周期baseline减少9.399573%，有效STLB miss与独立PIM walk为0；20个来源小文件SHA、323份资源及4个旧进程身份通过。原控制器已接续步长预取，资源/零swap正常，未改变定义或重跑；七单元仍未齐。[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer005-w4-stlb.md)。

## 2026-11-01 · Stage541交接接入新窗口并迁移监测

14:36复核86/120正式＋2gate，7B26/60；新增第5层前4层预热L1为13,240,501周期，相对自身baseline减少9.630049%，20个小文件SHA、316份资源及旧进程退出核验通过，已接续STLB。原stage541-7b同一监测迁移至本窗口，保持ACTIVE/30分钟；原84项交接ZIP及SHA保留，新增接收说明和更新接续文字。未重启、重跑或改变实验定义，剩34项依原队列推进。[接收说明](reports/handoff-20261101-stage541/RECEIVED.md)；[日志](docs/change-log/2026-11-01-stage541-handoff-received.md)。同步结果见接收发布回执。

## 2026-11-01 · Stage541第5层前4层预热baseline完成

14:30复核85/120正式＋2gate，7B25/60；新增baseline14,651,442周期，IPC0.294016043，已自动接续同单元L1。10个来源小文件SHA、172份资源及2个旧子进程退出通过，零swap，模型/布局/预算不变。当前只是baseline完成，尚无此条件优化收益或7B整体采样误差；交接ZIP保留原84项快照。[记录](docs/change-log/2026-11-01-stage541-qwen7b-layer005-w4-baseline.md)。

## 2026-11-01 · Stage541持续实验迁移交接

14:16:45冻结84/120正式＋2gate，7B24/60；新增第5层前1层预热四配置通过独立来源/计数/资源复核，相对自身baseline周期减少9.633795%/9.392911%/0.249053%。生成交接说明、接续文字、小文件清单及SHA256归档；实验、collector和旧聊天监测保持运行。多核切换、超大模型真实混合采样和万阶矩阵新采仍列为未完成，不混同功能TLB序列或旧真机数据。[交接](reports/handoff-20261101-stage541/HANDOFF.md)；[接续文字](reports/handoff-20261101-stage541/NEW_CHAT_PROMPT.txt)；[日志](docs/change-log/2026-11-01-stage541-handoff.md)。发布结果见归档外PUBLICATION.json。

## 2026-11-01 · Stage541首层两种预热八项完成

13:46独立核验80/120正式＋2gate，7B20/60。首层前4层预热STLB/stride为13,309,575/14,619,619周期，相对自身baseline减少8.922618%/−0.042009%；前1/4层预热的L1收益相差0.655867个百分点、STLB相差0.577262个百分点，仍是局部观察，不能替代七单元校准。80个小文件SHA、1471份资源及16个旧子进程通过；首层样本已确认归档，自动进入第5层样本生成。模型、硬件、资源和串行调度未改。[报告](reports/stage541-layer-sampling/REPORT.md)；[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer001-warmups-complete.md)。

发布补记：普通push和独立ls-remote已核验到`565505850b01ca16f7b18f921dd4aa8d0a98da65`，新增18个原始Git blob与来源SHA一致；没有混入其他任务改动。[回执](reports/stage541-layer-sampling/milestones/publication-layer001-warmups-complete-20261101.json)。

## 2026-11-01 · Stage541首层前4层预热L1配对通过

13:16独立验收78/120正式＋2gate，7B18/60。新增首层前4层预热L1为13,272,280周期，相对自身14,613,480 baseline减少9.177828%，加速1.101053×；20个来源小文件、453份资源记录及4个已结束子进程通过，已自动接续STLB。最低MemAvailable35.560303GiB、swap0，未改实验定义。七单元尚未齐全；GitHub只读查询已恢复，普通发布另记。[报告](reports/stage541-layer-sampling/REPORT.md)；[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer001-w4-l1.md)。

发布补记：普通push与独立ls-remote已核验到`e2bf8bb4da677082483a9d263f1fc7b26cf17d33`，本轮及此前Nov1接续、首层结果与连接失败记录全部补同步。旧失败证据保留，实验继续自动推进。[同步回执](reports/stage541-layer-sampling/milestones/publication-layer001-w4-l1-20261101.json)。

## 2026-11-01 · Stage541首层四配置完成并自动接续前4层预热

12:49核验77/120正式＋2gate，7B17/60。首层前1层预热步长预取器14,711,598周期，相对自身baseline周期减少−0.051523%，未见明确收益，负值保留；L1/STLB为8.521961%/8.345356%。前4层预热baseline14,613,480周期，已自动进入L1。50个小文件SHA、779份资源及已完成子进程身份核验通过，无新失败或定义变更，仍待七单元齐全。[报告](reports/stage541-layer-sampling/REPORT.md)；[日志](docs/change-log/2026-11-01-stage541-qwen7b-layer001-w1-complete.md)。本轮GitHub查询仍低速超时，普通同步结果待补记。

发布补记：结果提交`e2b8d26`已本地保存，18个新增原始Git blob与来源SHA相等。普通push连接GitHub:443失败，**本地已保存、GitHub未同步**；回执保留，原队列继续推进。

## 2026-11-01 · Stage541完成7B首层前1层预热Oracle配对

12:15冻结75/120正式＋2gate。新增7B首层baseline/L1/STLB，周期14,704,022/13,450,951/13,476,919，相对该单元baseline减少8.521961%/8.345356%；已自动接续步长预取器。30个小文件SHA、原始计数、378份资源及6个已结束子进程核验通过，资源正常、swap0。七单元未齐，不发布7B整体采样误差；未改定义、重跑或重启。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-11-01-stage541-qwen7b-layer001-first-pair.md)。

发布补记：`6c0bea4`已本地提交；查询超时后普通push连接GitHub:443失败，**本地已保存、GitHub未同步**。自动接续不受影响，保留监测继续普通重试。

## 2026-11-01 · Stage541恢复7B未运行的48项

用户要求停止后继续推进。核验无旧任务残留、同源输入与74项原始验收前缀后，新增仅处理48项后缀的接续入口；11:40启动，11:42实际进入首层baseline。原模拟器/配置/ROI/选层不变，独立用户服务禁止本任务swap，原8/32GiB等限制保持；72小时累计控制器运行预算扣除旧89896秒，剩169304秒，停止期间无进程时间不计。修复本地收集互斥、新身份读取和传输超时，12项检查通过，隐藏助手已运行。旧失败与结果保留，科学176项不重跑，新增case尚未验收。[运行报告](reports/stage541-layer-sampling/REPORT.md)；[接续合同](reports/stage541-layer-sampling/milestones/resume-plan-20261101.json)；[本轮日志](docs/change-log/2026-11-01-stage541-resume-unrun.md)。

收尾：补充2项收集锁检查通过，合计14项；新监测`stage541-7b`已ACTIVE。实现提交`25a2f14`已本地保存；直连push失败，临时SSH转发查询也超时并已关闭，**GitHub尚未同步本轮**，后续普通重试。11:51现场仍在首层baseline，旧72项没有重跑。

## 2026-10-31 · 科学176项收尾与LLM保护停止核查

现场回收并独立验收：Stage542于10月30日10:49:58完成176正式＋4gate，两种GESUMMV采样校准通过；ATAX/BiCG共6项优化收益误差未过预声明阈值，失败和负值保留。Stage541实际72/120正式＋2gate，7B完整stride已完成，周期减少0.056976%；7B入口8项后等待本地归档，10月30日18:11:34因任务进程swap保护终止，剩48项未运行。补回265,467,438B新样本并核验SHA；2,430个小文件和已完成测量资源通过，508个旧子进程及两控制器均无残留，未重启实验。旧本地进度因收集连接超时及助手退出而滞后，当前不能再写“正在运行”。[科学收尾](reports/stage542-science-sampling/REPORT.md)；[大模型状态](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-31-stage541-542-status-reconciled.md)。

发布补记：已普通push并独立ls-remote核验到`417d3fdb2d9445b13cbd320ead8c107302fae0ae`，包含此前未同步的`fe199bf`/`c08540f`；旧失败保留。两队列结束/安全终止、无残留且日志同步后，应用已确认删除联合自动监测`stage541`。剩余48项没有因此变成完成，后续恢复不得从头重复已验收case。[发布与结束回执](reports/stage541-layer-sampling/milestones/closeout-publication-20261031.json)。

## 2026-10-30 · Stage542首批完整Oracle配对已验收

09:02冻结科学7/176正式＋4gate，新增ATAX、BiCG、GESUMMV2048完整L1以及GESUMMV2048完整STLB；各自同轮baseline的周期减少为0.981589%、0.552683%、2.086464%和1.713040%。36个小文件SHA、原始计数、173份资源记录和8个旧子进程退出已复核。09:04现场四科学队列与7B预取器正常推进；采样单元未齐，不发布采样误差。修正一次临时本地检查对状态名称的误读，未改服务器或重跑。主Stage541仍63正式＋2gate，联合监测继续。[科学报告](reports/stage542-science-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-30-stage542-first-oracle-pairs.md)。

发布状态：结果已本地提交`fe199bf`；本轮ls-remote低速超时、随后普通push连接GitHub:443失败，当前**本地已保存、GitHub未同步**。不影响服务器自动接续，保留证据并在后续监测普通重试。

## 2026-10-30 · Stage542科学采样校准四负载并行启动

按用户要求新建科学完整/采样对照：4负载×44正式，共176正式＋4gate；选第1/6/16/26/32轮，前1/4轮连续预热，保留完整矩阵/CPU代码/全局页面。08:48启动，4gate与旧同输入/布局measurement完全等价且已本地复核，四个完整baseline正在CPU4/5/7/8同时运行，输入CPU9～12。沿用2GiB科学/8GiB合计/32GiB系统余量，主Stage541不变；现有监测已扩展到两队列。旧16项属于新硬件回放旧输入，并非万阶矩阵采样完成；本轮先校准已有真实科学捕获，更大新采仍未启动。[报告](reports/stage542-science-sampling/REPORT.md)；[方案](reports/stage542-science-sampling/PLAN.md)；[日志](docs/change-log/2026-10-30-stage542-science-parallel-sampling.md)。

08:55补记：正式3/176，GESUMMV2048/ATAX/BiCG的新完整baseline已通过并自动接续L1，4096 baseline仍运行；88份资源记录通过，未据此提前发布采样代表性或新优化收益。

## 2026-10-30 · Stage541完成7B完整STLB Oracle配对

08:21轮次冻结63/120项＋2gate。7B完整28层1+1的STLB周期407,091,646，相对同轮448,658,956 baseline减少9.264790%、加速及IPC比1.102108×；有效STLB miss和独立PIM walk归零，自然tag与合并等待另列。10个小文件SHA、原始计数和1,679份资源验收通过，旧进程退出已核验；07:49已自动接续完整步长预取器。7B采样误差尚待56项样本，不改定义或重跑。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-30-stage541-qwen7b-stlb-paired.md)。

发布补记：普通push与ls-remote核验到`1d87e0f07617827aff03123b910e5465fa326718`，本轮STLB与此前科学报告/失败记录已同步。

## 2026-10-30 · 科学full_pages完整16项结果回收验收

核查独立科学队列已于10月29日21:17完成，回传新快照并验证4gate＋16正式、183个小文件SHA和1,272份正式资源记录，无重跑。ATAX/BiCG/GESUMMV2048/4096的L1周期减少0.9816%/0.5527%/2.0865%/1.7371%；BiCG STLB及两项预取负收益保留。解释科学按完整迭代8+32预热/测量，不混同LLM层或decode；采样误差和更大矩阵仍未验证。原进程退出已现场核验，主Stage541不变。[完整报告](reports/latpc-science-full-pages-20261029/REPORT.md)；[本轮日志](docs/change-log/2026-10-30-science-full-pages-final.md)。

发布：结果已本地提交`dee199a`，GitHub连接检查与普通push重试均失败；当前**本地已保存、GitHub未同步**，保留失败记录，待网络恢复后普通重试。

后续补记：Stage541 08:21轮次恢复普通push并核验GitHub到`1d87e0f`，包含`dee199a`和`bbee817`；科学报告现已补同步，上段保留为初次失败历史。

## 2026-10-30 · Stage541完成7B完整L1 Oracle配对

05:34:55冻结62/120项＋2gate。7B同轮完整28层1+1 decode的baseline/L1为448,658,956/406,006,104周期，周期减少9.506743%、加速比及IPC加速比1.105055×；PIM有效L1 miss与独立walk清零，自然tag观察另列，不能混作实际miss。新增小文件SHA、原始计数与1,619份资源记录验收通过，05:29自动接续STLB；7B采样误差仍待后续样本。未改定义或重跑。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-30-stage541-qwen7b-l1-paired.md)。

07:35补记：网络恢复后普通push并通过ls-remote核验到`8aaf677d9a33aa5769526115abb6329df11a73cf`，本条验收、解释补充及失败日志已补同步；STLB仍运行，正式完成数未变。

## 2026-10-30 · Stage541完成7B完整baseline并接续L1

03:35冻结61/120项＋2gate。7B完整28层1+1 baseline为448,658,956周期、IPC0.286267，PIM L1/STLB MPKI1050.5237/26.9021，独立walk3,455,212、均值57.8902周期。03:14自动接续L1，尚无7B完整优化配对或采样误差；不能借用旧模型baseline。来源小文件哈希、计数与进程退出已核对，原定义与资源不变。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-30-stage541-qwen7b-baseline.md)。

## 2026-10-30 · Stage541收集器一次访问错误后继续运行

01:05核查发现00:40一次本地PermissionError，原助手随后继续更新且进程身份正常；没有重启、改代码或重跑，根因尚不能从repr确定，保留错误证据。正式仍60/120＋2gate，7B完整baseline扫描已推进至约5800万条，资源正常，无新性能结果。[运行记录](docs/change-log/2026-10-30-stage541-collector-transient.md)；[完整校准报告](reports/stage541-layer-sampling/REPORT.md)。

01:37补记：网络恢复后普通push并远端核验到`9101a58c180b9fe066e5b98f549b3232cfbfec41`，此前1.7B完整校准及失败日志已补同步，旧失败证据保留。7B完整baseline仍正常推进，正式完成数未变。

## 2026-10-30 · Stage541完成1.7B校准并自动接续7B

00:35冻结60/120项＋2gate。1.7B两种预热×四配置的完整工程校准通过预声明适用门槛：最大周期误差0.3424%、最大优化收益误差0.2273个百分点、baseline最大L1 MPKI误差0.2207%、walk延迟误差0.5143%。保留局部负向变化，不外推稳态/7B/超大模型；7B完整baseline已于00:30自动启动。60份原始output独立复算、120个output/producer SHA及新5项资源验收通过，未改定义或重跑。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-30-stage541-smollm17-calibrated.md)。

## 2026-10-30 · Stage541首批七单元加权估计

00:05:47冻结验收55/120项＋2gate。1.7B前1层预热的baseline/L1/STLB七单元已齐：周期误差−0.2580%/−0.0139%/−0.2910%，两项Oracle收益误差−0.2273/+0.0310个百分点；已到达项目通过预声明目标，预取器及前4层未齐，不能宣布整体校准通过。新增7项原始计数、70个小文件SHA与343份资源记录通过，head_tail样本已归档；队列自动继续，未改参数或重跑。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-30-stage541-first-weighted-estimates.md)。

## 2026-10-29 · Stage541末层前1层预热配对完成

23:35后冻结验收48/120项＋2gate。第24层前1层L1/STLB/stride周期减少6.2194%/5.7578%/1.5824%；五个选中层的前1层对照已齐，仍缺末层前4层和输出部分，尚无加权采样误差。四项哈希、计数及99份资源记录通过，新trace核验归档，自动进入末层前4层；资源正常，未改参数或重跑。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-layer024-first-pair.md)。

## 2026-10-29 · Stage541第19层配对齐全与阶段结果答复

23:28冻结验收44/120项＋2gate；第19层前4层L1/STLB/stride周期收益7.0396%/6.7633%/1.6537%，相对前1层变化−0.0477/−0.0251/−0.0538个百分点。四项哈希、原始计数及264份资源记录通过，自动接续第24层；七单元尚未齐全，仍无整体采样误差。完整1.7B的L1/STLB/stride收益7.1428%/6.5071%/1.4911%与局部窗口明确区分；7B与超大模型不提前外推。未修改代码或实验定义。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-layer019-paired-results.md)。

## 2026-10-29 · Stage541第12层预热齐全、第19层首批完成

23:05冻结验收40/120项＋2gate。第12层前4层L1/STLB/预取收益6.8182%/6.4412%/1.2656%，比前1层增加0.0200/0.0341/0.0554个百分点；第19层前1层四项完成，队列继续前4层。新增8项计数、80个小文件SHA和358条资源记录通过，五份新trace约481.092MiB；七单元未齐全，尚无整体采样误差。上轮积压日志已在8c69f27同步核验。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-layer012-warmup-and-layer019.md)。

## 2026-10-29 · Stage541第5层两种预热齐全、第12层首批完成

22:35冻结验收32/120项＋2gate。第5层前4层L1/STLB/预取收益7.0916%/6.7176%/1.6575%，比前1层分别增加0.0349/0.0580/0.0355个百分点；第12层前1层四项也完成，队列自动接续前4层。新增7项原始计数、70个小文件SHA和287条资源记录通过，四份新trace约390.258MiB；七单元未齐全，不发布整体采样误差或调整定义。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-layer005-warmup-and-layer012.md)。

## 2026-10-29 · Stage541第1层两种预热齐全、第5层首批完成

22:05冻结验收24/120项＋2gate。第1层前4层预热的L1/STLB/预取周期收益为7.0304%/6.7536%/1.7570%，比前1层预热增加0.5679/0.6749/0.2282个百分点；收益对预热敏感，不能宣布校准通过。第5层前1层四项已完成，队列自动接续前4层；新增7项计数、70个小文件SHA和331条资源样本通过。三个新trace共约299.989MiB，未扩大实验或修改参数。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-layer001-warmup-and-layer005.md)。

## 2026-10-29 · Stage541第1层前1层预热四项完成

第1层前1层连续预热的L1/STLB/步长预取分别减少6.4626%/6.0787%/1.5288%周期；前4层baseline也完成，比前1层baseline少0.50836%。21:36冻结验收17/120项＋2gate，队列继续前4层L1；七单元未齐全，不能据第一层宣布采样代表性或预热充分。5项原始计数、50个小文件SHA和240条资源记录通过；第1层新trace已核验归档，本地新trace合计约210.408MiB，未改实验定义。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-layer001-first-pair.md)。

## 2026-10-29 · Stage541完整预取参考完成并接续入口样本

1.7B完整四项参考已齐：步长预取167,512,395周期，较本轮baseline减少1.4911%、加速1.015137倍。本次独立验收正式完成12/120＋2gate，包括入口单元前1/4层预热全部8项，已自动接续第1层；首份约82.49MiB样本经SHA校验归档。入口测量没有PIM，微小负收益原样保留；七单元尚未齐全，不发布整层采样误差。原始计数、小文件SHA和资源记录全部通过，未改实验定义。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-prefetch-and-entry.md)。

## 2026-10-29 · Stage541完整1.7B Oracle三项参考已验收

1.7B完整24层1+1的baseline、L1、STLB参考均完成，周期170,047,991/157,901,727/158,982,772；本轮L1/STLB周期减少7.1428%/6.5071%，与Stage539同条件周期一致。控制器已自动接续完整步长预取器，正式完成3/120、gate完成2/2；整层样本尚未开始，不发布采样误差或超大模型收益。小文件SHA、进程身份、旧case退出及资源限制已复核，没有重跑或修改实验定义。[报告](reports/stage541-layer-sampling/REPORT.md)；[本轮日志](docs/change-log/2026-10-29-stage541-full-oracle-references.md)。

20:37网络恢复后已补同步`fd2aedc`和`028a912`，远端分支`codex/pim-vecmat-20261028`核验到达`028a9123ad64a3ba9908ecf2b19c3f5ecf972ae6`；此前连接失败保留在日志，实验持续运行。

## 2026-10-29 · Stage541统一整层采样校准已启动

冻结大小模型通用规则：首末层必选，中间三段各选中间层，另保留入口与输出头。1.7B/7B使用原完整混合trace，比对完整decode和7单元加权估计，前1/4层连续预热各测baseline/L1/STLB/步长预取；共120项正式校准，另2项入口等价检查。两项等价检查通过，1.7B完整baseline/L1已验收，周期170,047,991/157,901,727与Stage539一致；正在自动接续，尚无采样误差结论。32B/72B/405B仅冻结同一选层方法，未启动真实时序实验。宿主机流式读取改动未改变模拟硬件，7项本地测试通过；修复输出路径导致的配对哈希误报并保留证据。服务器仅RAM新增文件，本地收集助手及30分钟监测已启用。[方案](reports/stage541-layer-sampling/PLAN.md)；[报告](reports/stage541-layer-sampling/REPORT.md)；[检查点](reports/stage541-layer-sampling/CHECKPOINT.json)；[本轮日志](docs/change-log/2026-10-29-stage541-layer-sampling.md)。

启动、实现及首批验收提交`c0c12854c4c783734491b890064fc9849e663d8b`已普通push到`codex/pim-vecmat-20261028`，并用远端分支查询核验同一提交；后续运行状态由收集器持续更新，不代表120项已完成。

## 2026-10-29 · Stage540 PIM混合trace采样与时序入口

核实ChampSim已有PIM扩展；另窗口Virtuoso PIM讨论仍是移植方案，CPU Oracle/预取扩展不能视为PIM接入。沿用PIM路线，从完整1.7B/7B捕获提取并校验8个连续窗口，保留CPU/PIM依赖、PC/VA、精确宽度和全模型地址清单。完成两个前部窗口各baseline/L1/STLB/pc_role_stride共8项时序验收，L1 Oracle加速1.091430×/1.125712×，原预取器1.029041×/1.000145×。这是100万指令预热＋25万测量的诊断窗口，未完成代表性/预热校准，也未取得32B/72B/405B真实trace。使用匿名内存回放，服务器持久新增0字节；10项测试及8进程无残留核验通过。[报告](reports/stage540-sampled-traces/REPORT.md)；[方法与代码](experiments/stage540-sampled-traces/README.md)；[本轮日志](docs/change-log/2026-10-29-stage540-pim-sampled-traces.md)；[检查点](reports/stage540-sampled-traces/CHECKPOINT.json)。

实验提交`22fe379cbb501a61f18bb308c7c50bd27123360b`已普通push，并核验GitHub分支`codex/pim-vecmat-20261028`收到同一提交。

## 2026-10-29 · Stage539超大模型MPKI明确分母与时序指标缺项

回应用户对超大模型MPKI、Oracle及PTW延迟的追问：从12份原始小文件复核24组逐token计数，发布12组第二token的L1/STLB标签miss/千条PIM。明确这些是串行立即填充的功能计数，不能代替有时序MPKI、独立walk或Xeon MPKI；Oracle周期、PTW延迟、PTE服务层级和完整decode IPC均未测，JSON用null而非0。原“15项完成”仅是已运行案例完成，超大模型微架构评估仍未完成；保留原始证据，未新增实验或提高资源额度。[指标与缺项](reports/stage539-full-model/MICROARCH_METRICS.md)；[本轮核查日志](docs/change-log/2026-10-29-stage539-microarch-metric-gap.md)。

本次核查提交`074165af379c875385d4d58f91284c8818557806`已普通push并核验远端，同时补同步此前因网络失败留在本地的监测删除回执；下面的“收尾未同步”描述保留为历史，已不再是当前状态。

## 2026-10-29 · Stage539结果同步核验与监测删除

GitHub分支`codex/pim-vecmat-20261028`已现场核验包含最终结果提交`4f7ca2ef4b7737e22580e291e385b39149bf092e`。12项功能回放、3项1.7B完整24层1+1时序对照全部完成；本轮仅补记同步回执，未重跑或新增实验。`stage539`自动监测已由应用工具确认删除。[收尾回执](docs/change-log/2026-10-29-stage539-sync-close.md)；[实验报告](reports/stage539-full-model/REPORT.md)。

最终实验结果已同步；新增的监测删除回执及网络失败记录连续4次普通push连接失败，当前本地已保存、GitHub未同步这部分收尾记录。不要重跑已完成实验。

## 2026-10-28 · Stage539全部15项完成与最终Oracle配对

12项大模型完整权重投影功能回放和3项真实1.7B完整24层时序回放全部验收。相同full_pages、同布局、1+1 decode窗口下，baseline为170,047,991周期，L1 Oracle为157,901,727（减少7.1428%、1.076923倍），STLB Oracle为158,982,772（减少6.5071%、1.069600倍）。最终163文件快照经服务器/本地独立核验，25,437条资源样本通过，19个任务进程组无残留。超大模型功能计数仍不等于其推理加速比；旧单矩阵和旧matrix_base_vector基线不混用。[最终报告](reports/stage539-full-model/REPORT.md)；[配对数据](reports/stage539-full-model/timed-comparison.csv)；[收尾日志](docs/change-log/2026-10-28-stage539-final.md)。完成最终同步后删除本轮监测，不新增实验。

## 2026-10-28 · Stage539完整模型权重工作集与full_pages对照

纠正单矩阵不能代表真实模型工作集的问题：完成32B/72B/405B全部449/561/883张权重投影矩阵、连续两token、两布局/两页大小的12项功能TLB序列，独立计数与初次145文件证据核验通过。活跃GEMV权重地址范围59.6/133.1/752.0GiB；保留跨矩阵和跨token状态，但功能计数没有CPU/KV/PTE时序，不能当Oracle加速比。同时运行真实1.7B完整24层1+1混合trace的full_pages新baseline/L1/STLB三项：baseline/L1已通过服务器与本地验收，周期170,047,991→157,901,727，减少7.1428%、加速1.076923倍；STLB自动接续后仍运行。最新160文件快照已核验。30分钟自动监测继续，不提高物理资源边界。[报告](reports/stage539-full-model/REPORT.md)；[代码入口](experiments/stage539-full-model/README.md)；[检查点](reports/stage539-full-model/CHECKPOINT.json)；[详细日志](docs/change-log/2026-10-28-stage539-full-model-working-set.md)。

前两次普通push因GitHub 443网络连接失败；第三次已成功，`git ls-remote`确认远端为配对结果提交`6c780b2`，代码、结果和日志已同步。失败经过保留在详细日志中。

## 2026-10-28 · Stage538重复测量、步长诊断与采样校准

继续完成232项真机测量、78项PIM校准及8个小gate。真机补足3对perf/5对wall；32768²行间增加64B使大页相对耗时从约慢3倍变为快13.4%，LLC miss下降而PTW增加，保留所有负收益。PIM增加完整2048×4096参考与1/8/16块窗口/分段，发现约1%周期误差会淹没约0.03%的Oracle收益，现有方法尚不足以外推完整大模型。CPU4启动异常与联动中止均保留，仅补跑2项；最终无残留任务，新增约127.9MiB，未提高资源限额。[实验报告](reports/stage538-sampling-calibration/REPORT.md)；[脚本入口](experiments/stage538-sampling-calibration/README.md)；[详细日志](docs/change-log/2026-10-28-stage538-sampling-pairs-stride.md)。

实验提交`7ec4dec`已普通push并核验GitHub分支`codex/pim-vecmat-20261028`。

## 2026-10-28 · Stage537完整页面翻译与大尺寸算子试跑

独立新增full_pages、指令内同页复用和参数化输入，保留旧模式及计算黑盒。完成48项真机行/列主序4k/THP GEMV试跑、38项PIM baseline/Oracle及2项逐条trace等价性对照；Release/ASan验收通过。使用32B/72B/405B配置对应矩阵形状及32768²科学矩阵，未加载完整模型；大尺寸PIM仅前128输出、完整归约维，不作全模型或代表性采样结论。完整保留THP变慢样本及启动/构建失败，独立核对1036个证据文件和原始计数。结束无残留任务，新增约240.4MiB，真机峰值RSS约2.02GiB。[实验报告](reports/stage537-scale-pilot/REPORT.md)；[实现入口](experiments/stage537-scale-pilot/README.md)；[本轮日志](docs/change-log/2026-10-28-stage537-full-pages-scale-pilot.md)。

实验提交`0e9d9dd`已普通推送并核验GitHub分支`codex/pim-vecmat-20261028`；此前未同步的采样方案提交也已补同步，下面保留的网络失败记录为历史状态。

## 2026-10-28 · 两布局的大规模负载与采样方案

按用户要求同时考虑行/列主序，提出真实尺寸算子实测、参数化地址/指令源和连续窗口采样组合。核对Qwen32B/72B官方固定配置与Meta的405B构造参数，计算单张FFN矩阵270/462/1664MiB；补充大矩阵容量、当前资源快照、采样预热/加权/误差要求及现有流式输入和逐页元数据的边界。6项容量断言通过，未下载权重、恢复旧任务或新增正式实验。[设计与执行顺序](docs/design/large-workload-sampling.md)；[来源与预算](reports/scale-sampling-20261028/budget.json)；[本轮日志](docs/change-log/2026-10-28-large-workload-sampling-plan.md)。

本轮两次普通推送均因网络断连失败；最终远端仍为此前c8a3e91。本地已保存并提交，GitHub未同步本轮方案，失败证据保留。

## 2026-10-28 · 保留两条分支并采用向量矩阵乘

按用户选择创建matvec参考分支与当前vecmat分支，均从f6db533起步，现有未提交源码改动保留。固定A[输入,输出]及y←y+xA，建议当前沿用列主序A；行主序配合逐行读取/输入广播作为后续对照。补充oneMKL/Netlib依据、三项页面几何核验及公平计数边界，未改实现或启动实验。[设计合同](docs/design/pim-vecmat-layout.md)；[分支与核查日志](docs/change-log/2026-10-28-vecmat-branches-layout.md)。

## 2026-10-28 · PIM乘法方向与累加语义

核对功能模拟公式：按A[输入,输出]是xᵀA向量矩阵乘并累加；按W=Aᵀ、W[输出,输入]则是Wx矩阵向量乘并累加。只换记号不改访存/翻译；对固定A直接交换方向会改变结果。精确算例通过，保存小型源码哈希/摘录，未改实现或重跑。[语义与影响](docs/change-log/2026-10-28-pim-vector-matrix-semantics.md)。

## 2026-10-28 · CPU推理与ISA视角的布局补充

固定W[输出,输入]后，当前BF16 CPU权重是输入维连续的行主序，PIM直接沿用。只读核对真机参考内核：逐输出连续点积，源码哈希匹配旧构建；PIM四槽则交替推进最多128个输出。同布局不等于同访问顺序或同TLB压力，其他打包后端须分别核查。未改实现或新增实验。[体系结构分析与CPU证据](docs/change-log/2026-10-28-cpu-pim-layout-architecture.md)。

本轮本地已保存；两次普通push因网络断连失败，已核验远端未收到新提交，GitHub尚未同步。

## 2026-10-28 · 完整页面原则与PIM权重布局确认

记录用户选定的完整访问页面翻译原则，同页复用和walk合并仍允许。只读核对实际Stage513构建调用：权重指针和步长直接传给PIM，无额外矩阵转置；当前A[输入,输出]列主序与W[输出,输入]行主序是同一字节布局。两项算术核验及本地/服务器原生源码哈希一致，未改模拟器/配置或重跑；旧expanded仅覆盖方向获确认，旧收益不能直接沿用。[布局解释、证据与后续合同](docs/change-log/2026-10-28-pim-weight-layout.md)。

## 2026-10-28 · x86手册与PIM地址契约复核

核对Intel SDM有效地址、分页/TLB及AMX TILELOADD：两个基址不等于只需两页映射，完整列主序32×32块是32段矩阵加1段向量。冻结Stage534只对矩阵2B基址与64B向量计时，其余页由静态映射处理；该简化不能直接代表普通x86分页语义。三个小源码哈希及六个几何例子核验通过，未改代码/配置或重跑；旧收益保留其地址模型边界。[手册依据、算例和建议](docs/change-log/2026-10-28-x86-pim-address-contract.md)。

## 2026-10-27 · Stage536进展复核与GitHub补同步

09:34现场核验仍为7/21项：1.7B七项完成，7B转换和14B参考执行保持昨晚资源守卫停止状态，无本轮残留进程；未重启或增额。昨晚待推送的失败记录已普通push并核验到1db9661，保留历史网络失败证据。[本次记录](docs/change-log/2026-10-27-stage536-status-sync.md)。

## 2026-10-26 · Stage536资源守卫触发，Qwen队列停止

22:43:37自动启动14B参考执行后，22:43:41触发RSS/swap联合守卫，7B转换与14B参考执行被停止；现场确认无残留任务进程。触发时RSS/swap数值未记录、两份资源报告为空，不能确定具体分项，未盲目重启或增额。1.7B七项仍有效，7B采集保留，整体7/21项。失败小证据及冻结源码核对通过；stage536监测自动化已删除，避免无任务可推进时重复巡检。[停止交接](reports/stage536-multimodel/STOPPED_20261026.md)；[本次日志](docs/change-log/2026-10-26-stage536-resource-guard-stop.md)。

## 2026-10-26 · Stage536 1.7B七项完成，7B自动采集通过并进入转换

1.7B于21:56:01全部七项通过，本地50个小文件验收和原始计数复算通过；新增PTE-L1D/L2/LLC周期减少0.3358%/0.2934%/0.2004%。原控制器21:56:06自动接续7B，参考检查通过后21:56:21开始采集，14B按内存准入等待。修正只读监控对既有bash exec gzip的识别，未改实验或重启进程。22:24采集覆盖通过并自动转入转换（394次GEMV、13,809,152条PIM），14B继续等待系统内存准入。整体7/21项，仍为1＋1短窗口。[完整七项报告](reports/stage536-multimodel/SMOLLM17_COMPLETE_20261026.md)；[本次日志](docs/change-log/2026-10-26-stage536-smollm17-complete-qwen-start.md)。 22:33普通推送恢复，已核验远端包含此前待同步结果；转换继续推进。

## 2026-10-26 · Stage536 1.7B首批四项完成，PTE三项自动接续

1.7B全层1＋1的baseline、PIM L1/STLB/PWC已完成，35个小型证据文件下载及四项独立复算通过；理想L1/STLB测量周期分别减少0.3799%/0.3710%，PWC减少0.0209%。保留自然tag/有效miss及walk合并的不同口径，新增只读导出和复算脚本。PTE三项21:19自动启动，7B/14B控制器继续等待1.7B七项通过；尚非21项最终结果，未改实验定义或额度。[首批结果](reports/stage536-multimodel/SMOLLM17_PARTIAL_20261026_2123.md)；[本次日志](docs/change-log/2026-10-26-stage536-smollm17-first-four.md)。

## 2026-10-26 · Stage536资源限额获明确批准、1.7B四路回放

用户明确回复批准48GiB新增文件、40GiB任务内存、80GiB磁盘保留、16GiB系统可用内存及零swap方案，并要求三个模型并行推进。授权已追加本地及服务器，未重复启动或改写冻结配置。1.7B trace转换/覆盖验收通过，20:42 baseline/L1/STLB/PWC四项开始并行；7B/14B控制器存活并自动等待前置验收，无需再确认。[批准凭据](reports/stage536-multimodel/EXPLICIT_APPROVAL_20261026.json)；[本次日志](docs/change-log/2026-10-26-stage536-explicit-approval.md)。 20:53巡检四项继续前进、无新完成；此前网络失败的日志已普通重试同步，保留失败证据。

## 2026-10-26 · Stage536夜间自动监测和接续已设置

用户授权夜间监测、前序结束后自动开始后续且不再逐项询问；按前述48GiB存储/40GiB内存方案记录有界接续授权，原待确认预算另存保留。20:29服务器Qwen接续控制器已启动，等待1.7B七项通过后自动放行7B/14B；每15分钟的本聊天巡检已启用。新增合计存储守卫通过Windows/Linux各4项测试，冻结的1.7B驱动和模拟器未改，7B/14B此时仍处于等待而非计算中。[夜间运行规则](reports/stage536-multimodel/NIGHT_MONITOR.md)；[本次日志](docs/change-log/2026-10-26-stage536-night-continuation.md)。

## 2026-10-26 · Stage536多模型并行准备与1.7B子队列启动

核查现有1.7B/7B/14B全层BF16权重，完成多模型形状合同与最多六路调度；1.7B参考验收和驱动检查通过，19:58在原内存/磁盘限额内启动全层1＋1、七项baseline／Oracle子队列，回放最多四路。20:07采集验收通过并进入转换，尚无Oracle结果。7B/14B尚未启动，新增48GiB与40GiB进程树内存预算待批准；三模型完整8＋8估计约309GiB，不能误称已启动。没有修改模拟器、删除历史文件或重算旧加速比。[计划与预算](reports/stage536-multimodel/PLAN.md)；[启动日志](docs/change-log/2026-10-26-stage536-multimodel-start.md)。

## 2026-10-26 · Stage535完整LLM baseline／Oracle七项完成

完整28层8＋8于15:20全部通过，15:53现场核验并完成七项独立复算；最终PTE-LLC周期减少0.2953%，理想L1/STLB为1.5666%/1.5570%。本轮已无活动进程或排队项，新增存储21.055GiB、资源守卫未触发。保留全部中间记录，仅扩展只读复算脚本的最终完成/配置一致性核查；未启动敏感性检查。[最终报告](reports/stage535-llm-oracle/FINAL_REPORT_20261026.md)；[完成日志](docs/change-log/2026-10-26-stage535-complete.md)。

## 2026-10-26 · PIM提前翻译的设计来源与处理器先例

追溯到9月14日Stage3提交，提前翻译已是明确基线选择，并保留late_address对照；这由自定义ChampSim扩展实现。核对Intel Sandy Bridge手册与开源BOOM文档/源码，确认内部取数、地址准备与运算/数据就绪分离有先例，但不能据此认证PIM具体队列参数、合并比例或整套硬件。本次仅补充依据，未改实验或启动新对照。[依据与边界](docs/change-log/2026-10-26-early-translation-precedents.md)。

## 2026-10-26 · 旧矩阵基址版本的累加依赖与同页合并

核对原生GEMV循环和Stage524冻结源码：四条输出累加链的计算保留RAW依赖，但地址GPR就绪后可提前翻译；同链跨轮基址增加64B，因而多个在途请求可以共享同一个4KiB映射。旧STLB请求计数包含继承walk返回路径的合并等待者，不等于独立STLB查询失败次数。本次仅静态核查，未改代码、配置或运行中的Stage535队列。[源码依据与解释边界](docs/change-log/2026-10-26-stage524-loop-translation-overlap.md)。

## 2026-10-26 · Stage535正式回放6/7完成

13:24现场核验：完整28层8＋8新增PTE-L1D/L2通过，周期减少1.5226%/1.4383%；六项均完成独立复算。仅PTE-LLC运行中，回放约46.3%的总指令，预计今日15–16时结束。未改实验或重跑；只扩展只读取证/复算脚本以保留分时点记录。[最新进展](reports/stage535-llm-oracle/PROGRESS_20261026_1324.md)；[本次日志](docs/change-log/2026-10-26-stage535-six-of-seven.md)。

## 2026-10-26 · Stage535正式回放4/7完成

完整28层8＋8已完成重采与输入验收，baseline及L1/STLB/PWC四项正式结果通过独立复算；理想L1/STLB周期减少1.5666%/1.5570%，PWC减少0.0179%。PTE-L1D/L2运行中、LLC排队，预计今日15–16时完成；资源守卫正常。只修正只读进程快照对taskset exec的误报，未改实验配置或重跑。[进展报告](reports/stage535-llm-oracle/PROGRESS_20261026.md)；[本次日志](docs/change-log/2026-10-26-stage535-progress.md)。

## 2026-10-25 · Stage535 LLM baseline／Oracle 启动

现存完整28层1＋1短窗口baseline与Oracle试跑已启动；用户批准40GiB新增预算、115GiB磁盘保留和55GiB累计上限后，完整28层8＋8重采/验收/回放主队列已启动，等待试跑通过。使用同版Stage534、同布局baseline，不复用旧周期。参考接口与计数验证通过，正式性能结果尚未产生；整轮暂按24–36小时规划。[运行方法与预算](reports/stage535-llm-oracle/PLAN.md)；[状态摘要](reports/stage535-llm-oracle/SUMMARY.json)；[本次日志](docs/change-log/2026-10-25-stage535-llm-oracle-start.md)。

## 2026-10-25 · 开题答辩汇报材料

结合所附报告和项目生成两页Word，包含两项问答、选题修改建议、文献阅读及论文选题评价，填入用户确认的教师与通过结论。逐页排版检查通过，个人材料仅本地保存；本次未改动实验，当前代码仍为Stage534。[匿名生成记录](reports/proposal-defense-20261025/README.md)；[本次日志](docs/change-log/2026-10-25-proposal-defense-document.md)。

## 2026-10-25 · Stage534 分阶段 PIM 与翻译统计

新增部分积/旧累加器分阶段执行、有限计算流水和真实 TLB 查询/独立 walk/PTE 层级归属统计。Linux Release 与 ASan/UBSan 验收通过，24 个旧场景完整 JSON 保持一致，冻结父源码未变。已提供同参数匹配配置生成器；未启动正式大模型或敏感性实验，未提高资源限额。[实现与验收报告](reports/stage534-split-pim/README.md)；[本次记录](docs/change-log/2026-10-25-stage534-split-pim.md)。

## 2026-10-25 · PIM 设计资料与 Stage533 实现复核

读取用户指定仓库和论文，形成修改建议：保留详细翻译模型与已有有界 PIM 后端；优先分离部分积启动和旧累加器等待，澄清请求/独立 walk/合并计数及单基址契约。外部资料详细对照仅本地保存，GitHub 同步本项目建议。未修改模拟器、配置或启动实验。[建议与代码落点](reports/ilpim-design-review-20261025/README.md)；[本次记录](docs/change-log/2026-10-25-ilpim-design-review.md)。

## 2026-10-25 · Stage524 同页翻译合并机制

静态核对同页合并、地址提交和计数代码：合并由 MMU 按地址空间与 4 KiB 页号执行；每条 PIM 指令仍恰好提交矩阵基址与向量两个请求。799712 个 PIM walk 路径请求中，799680 个属于矩阵基址，32 个属于向量。合并等待者沿用先发请求的返回路径，不代表每个等待者都独立查询 STLB。未修改模拟器、配置或重跑实验。[机制与模型边界](docs/change-log/2026-10-25-stage524-merge-mechanism.md)。

## 2026-10-25 · Stage524 翻译计数口径复核

复算既有正式结果：PTE L1D/L2/LLC 对照的独立 PIM walk 均保持 305352 次；请求 MPKI 降低主要来自合并等待减少，不能解释为同等比例的 walk 减少。基线独立 PIM walk 平均 97.56 周期；页表最终服务层级只能给出 CPU/PIM 合计。没有修改模拟器或启动实验。[复算与澄清记录](docs/change-log/2026-10-25-stage524-translation-accounting.md)。

## 2026-10-23 · 14B页配对续作

六模型GEMV及14B完整decode输入A/B已补齐，共224次正式、80次对应预验收。14B decode A/B耗时减少5.028%/1.564%，14B GEMV为-2.413%，负结果保留；独立复算通过，37页Word补充版已完成逐页验收。[Word与来源清单](reports/experiment-guide-paired-20261022/README.md)；[本日记录](docs/change-log/2026-10-23-native-paired-14b.md)。

## 2026-10-22 · 补齐GEMV与14B页策略配对

五个模型的140次正式GEMV页对照及14B输入A的28次完整decode配对已完成复核。输入B第22次因2个minor停止，四次定位观察保留；剩余活动在GEMV gate再次缺页，v2诊断复现与后台迁移同时发生的缺页；v3固定局部页准备并等待稳定后重新完整配对中。用户已批准仅本轮14B保留20GiB系统可用内存；算术库、输入、8+8窗口和验收门槛未改，准备版本明确区分。[本轮过程与最终追加记录](docs/change-log/2026-10-22-native-paired-completion.md)。

## 2026-10-22 · 实验结果与代码学习手册

生成28页Word文档，按本科生水平解释大模型、科学计算、随机访问负载，重点梳理代码结构、工具、ROI与指标计算，并提供工业界及申博面试提炼。附31个小文件来源哈希、结果索引和生成脚本；23表、4图、4公式，逐页渲染检查通过。
本次未启动新实验，保留14B页策略与完整LLM Oracle未完成边界，不把大页效果或walker活动当纯翻译收益。
[Word及生成与校验文件](reports/experiment-guide-20261022/README.md)；[本次详细记录](docs/change-log/2026-10-22-experiment-guide-word.md)。

## 2026-10-22 · 取消转存并删除旧长窗口trace，释放80.941GiB

用户明确停止传输，并要求删除旧长窗口全部约80.94GiB trace。服务器mixed/native两份载荷已删除，可用空间约112GiB；本地36个下载片段也已清理，释放约11.711GiB。
保留21个小型说明/校验文件及历史结果，双份小档案校验通过；3896个其它受保护文件元数据不变。本次没有完成完整trace备份，重跑该旧长窗口须重新采集和转换。未启动新实验。
[删除范围、转存取消与复现边界](docs/change-log/2026-10-22-delete-old-long-traces.md)。下方“仍保留、待决策”为先前时点记录，已由本条更新。

## 2026-10-22 · 第二轮磁盘清理，释放0.524GiB

删除1182个可重建的GEMM/ChampSim/Virtuoso编译目标文件，保留源码、程序、库、模型及原始证据；磁盘可用30.719→31.243GiB。运行内存可用约56.621GiB，无需强制清除Linux文件缓存。
旧长窗口转换trace约55.75GiB仍保留，是否删除另行请求用户确认；本轮未启动实验或提高资源上限。
[详细清理记录](docs/change-log/2026-10-22-second-resource-cleanup.md)。

## 2026-10-22 · ASAP条件估计与Utopia原生负载子集

独立Xeon仓库完成98次正式、最终7次gate；GUPS/XSBench小页STLB MPKI约17–76，明显高于既有LLM。9GB XSBench THP未通过页覆盖门槛，失败保留，仅有小页正式结果。
ASAP形式的7B条件投影约2%耗时下降（假设消去一半关键路径walk成本）；不能将既有约4%大页收益全当纯walk损失，也不拼接GEMV/14B缺失配对。
独立仓库分支`codex/larger-model-perf-20261021`，提交`485a276`已同步本地/服务器/GitHub，1209报告文件哈希一致，实验已结束。
[完成摘要](reports/xeon-asap-utopia-20261022/REPORT.md)；[完整变更日志](docs/change-log/2026-10-22-asap-utopia.md)。

## 2026-10-22 · 7B/14B GEMV-only 扩展与 L1 TLB 路径补充

新增12次gate与48次正式PMU全部完成，旧96次仅复算L1路径等指标。7B/14B的GEMV时间占比99.314%/99.114%，读L1路径代理0.394867/0.337642 MPKI；GEMV是当前decode主要耗时对象，但不等于翻译占同样比例。
原二进制、全层BF16、8预热+8测量、CPU2单线程不变，沿用已获批14B限额，不下载模型。新活动保留9/15minor，全部0major/进程swap；不替代原14B未完成的零缺页、大页对照。
独立仓库数据提交dad790e，131个报告文件在Git归档内逐项校验通过。[完成报告](reports/xeon-gemv-large-20261022/REPORT.md)。
本地及服务器结果完整保存；网络恢复后独立仓库完整报告和日志已推送GitHub，最终日志提交34177e1。此前三次push失败经过保留。

详情：[实验定义、验收进展及解释边界](docs/change-log/2026-10-22-gemv-large.md)。

## 2026-10-22 · 已授权清理完成，释放约15.16GiB

删除指定GEMM输出381个文件、下载缓存230个文件及2385个旧编译中间文件；原始输出中的253个小型说明/JIT证据已双份存档。源码、Git、静态库、当前模型、Xeon原始结果及其他历史trace保留。
操作后空闲约33.50GiB，随后复核33.56GiB，恢复14B的28GiB磁盘保留线；缺页故障与实验未完成状态不变，没有启动新实验。

详情：[删除范围、保留证据和核验](docs/change-log/2026-10-22-authorized-cleanup.md)。下面的只读盘点是清理前快照。

## 2026-10-22 · 磁盘只读盘点与清理候选

Linux文件系统总量461.140GiB、已用418.062GiB、普通用户可用19.583GiB。当前PIM主历史目录111.744GiB、其他历史副本31.291GiB，新增Xeon模型46.078GiB；原始测量/报告目录很小。
已列出本项目2385个编译中间文件候选2.664GiB及下载缓存0.309GiB，合计仍不足以恢复14B的28GiB保留线。旧长trace约80.945GiB，需先核实备份/重建链再决定清理。没有删除文件、修改资源上限或启动实验。

详情：[容量、数据分类和清理边界](docs/change-log/2026-10-22-disk-audit.md)。详细主机清单仅保存在本地忽略目录；GitHub仅发布脱敏汇总，首次push低速超时，本地已保存、远端同步待确认。实验执行状态仍见下面10月21日条目。

## 2026-10-21 · 14B原生实测未完成验收：保留数据与缺页失败

完整48层BF16 14B已实际运行；原THP配对和独立4k矩阵均因零缺页验收失败而停止。保留输入A的11条有效前缀（5wall、各组2perf）及全部失败，B未启动，不报告14B大页收益。峰值RSS27.676GiB、5次wall中位数1826.153ms/token；完整复算原件与169文件Git归档校验已保存。

独立仓库本地/服务器均为758207d，服务器工作区干净。两个GitHub仓库收尾推送均因网络连接/低速超时失败：本地已保存，GitHub未同步本轮最新结果。

详情：[14B实测报告](reports/xeon-native-14b-20261021/REPORT.md)、[修改与失败记录](docs/change-log/2026-10-21-native-14b-perf.md)。

## 2026-10-21 · 7B原生实测与阶段A页大小/输入对照完成

Qwen2.5-7B全层BF16完成24次perf+3次wall；合计STLB-miss MPKI0.02347743，读walker活跃0.056163%，wall857.18625ms/token。首次预验收轻微缺页失败保留，正式全部零缺页与完整计数。
阶段A另完成12次预验收、56次正式采集；7B两输入的大页配对耗时减少4.26349%和4.00868%。
统一汇总135M/0.5B/1.7B既有页策略与新7B的CPI/PTW PKI/WCPI、L1路径代理、STLB MPKI和RSS。
正式样本全部零缺页/进程swap、PMU running100%，355个报告文件在工作区及Git归档中的SHA256均通过。
独立仓库本地/服务器均为17d3715，服务器工作区干净；收尾普通push仍因超时/连接重置失败，最新结果本地已保存、GitHub未同步。

详细记录：[7B与阶段A完成证据、对照范围和同步状态](docs/change-log/2026-10-21-7b-native-perf-phase-a.md)。

## 2026-10-21 · 7B/8B Xeon 实测资源核查

现场磁盘约72.62GiB、可用内存约54.61GiB。编译候选和pip缓存约3.98GiB，仍不足以在原64GiB保留线内加入7B BF16模型。
用户随后批准仅本轮24GiB地址空间/56GiB磁盘保留、系统可用内存仍≥32GiB；已启动7B固定权重下载，未删除历史文件。正式采集须通过预验收。

详细记录：[核查证据、预算提案与测量范围](docs/change-log/2026-10-21-larger-native-model-budget.md)。

## 2026-10-21 · Xeon 大页配对与 Virtuoso Oracle 迁入

三个完整 decode 负载完成 18 次预验收、174 次原生采集，保留 144 份 perf 与实际页覆盖率。
135M 耗时增加 2.46%，Qwen0.5B 减少 3.04%，Smol1.7B 减少 5.87%；不是理想 TLB Oracle。
模拟 Oracle 已进入既有 Virtuoso 仓库，三路径合成检查通过；完整 LLM Oracle 尚未启动，SIFT/Pin 4 兼容与轨迹验收待完成。
独立 Xeon 分支已推送 `0c7168b`，Virtuoso 本地/服务器提交 `aa0b578`，自有远端地址待提供。
本项目总日志保存在 `codex/xeon-thp-oracle-20261021`；两次 GitHub 推送连接失败，当前本地已保存、此项目 GitHub 未同步。

详细记录：[两条路线、完整证据和比较边界](docs/change-log/2026-10-21-native-thp-virtuoso-oracle.md)。

## 2026-10-20 · 模型内部 GEMV 单独测量

独立Xeon仓库新增权重GEMV入口/出口计数，四模型24次对照验收、
96次正式原生短窗口采集完成，保留96份逐算子JSON和96份CSV。
GEMV占插桩后decode约91.5%–98.5%，读写合计STLB-miss MPKI仍小于1；
插桩开销、7–9次minor fault和事件范围限制均已记录。
独立仓库main已推送`6a51f32`，未改PIM模拟器或启动Stage533正式实验。

详细记录：[GEMV原始计数、实现路径与比较边界](docs/change-log/2026-10-20-native-gemv-only.md)。

## 2026-10-20 · 三个新增大模型的 Xeon perf 采集

独立原生仓库新增SmolLM2-135M、Qwen2.5-0.5B-Instruct、SmolLM2-1.7B-Instruct，
6次窗口预验收、3次实际指令核验和63次正式perf采集全部通过。
保留63份原始计数CSV、TLB MPKI、walk/token、walker活动及逐次元数据；没有使用oneDNN。
读walker活跃周期约0.1196%–0.1910%，不能解释为可消除的CPU停顿。

详细记录：[新增模型、结果与比较边界](docs/change-log/2026-10-20-additional-native-models.md)。

## 2026-10-20 · 科学计算原生 MMU / TLB / walker 测量

独立Xeon仓库完成ATAX、BiCG、两种GESUMMV与32768阶BEM的5例全尺寸预验收，
以及7组事件各3次、合计105次正式采集。使用原CPU参考算术，输出与历史结果一致；
全部事件running=100%，保留TLB MPKI、walker、页大小和缺页统计。
未启动PIM模拟器实验，不能与旧模拟器周期混算加速比。

详细记录：[科学负载实测与结果边界](docs/change-log/2026-10-20-scientific-native-perf.md)。

## 2026-10-20 · Xeon AMX / AVX 实际执行核验

独立原生实验补充同二进制的动态指令验收：prefill 实际执行 AMX BF16，
正式 decode 实际执行 AVX-512 BF16，不能称为 AMX decode 测量。
原21次短测量进程耗时共107.18秒，ROI共32.40秒；未改变模拟器或性能基线。

详细记录：[指令执行证据与实验范围澄清](docs/change-log/2026-10-20-xeon-isa-audit.md)。

## 2026-10-20 · 独立 Xeon 原生 perf 测量

新建独立私有仓库 `fallsnow383hust-spec/xeon-llm-perf`，复用相同 DeepSeek 28 层、
8 预热+8 测量 token 负载。7 组事件各 3 次，共 21 例通过；需求读 page-walker
活跃周期约 0.08730%，不能当作可消除的停顿比例。未改变本项目模拟器和正式实验配置。

详细记录：[独立仓库、测量定义与结果边界](docs/change-log/2026-10-20-xeon-native-perf.md)。
新仓库初始代码已推送；结果和本交接记录遇 GitHub 网络超时，本地已保存，远端同步待核验。

## 2026-10-19 · 磁盘空间只读盘点

当前有效代码仍为Stage533。本次核查主目录111.744GiB、其他PIM-GEMV历史副本31.291GiB；Stage533服务器新增实验目录为0。本项目三处已核实的可重建编译文件约2.847GiB，不足以恢复125GiB空闲门槛。保留全部数据，未删除文件、下调限制或启动实验。

详细记录：[磁盘盘点与小验收预算建议](docs/change-log/2026-10-19-disk-audit.md)。本次盘点日志本地已保存；脱敏推送遇GitHub连接超时，尚未同步，不影响此前已同步的Stage533代码。

## 2026-10-19 · Stage533 · 有容量上限的 PIM 黑盒

按用户确认的简化方向，把 PIM 翻译后的执行改为固定组归属、有限队列、计算互斥、有限结果缓冲、受限返回与 CPU 合并。默认两组、每组计算96周期、每条返回128B；不增加 PIM 数据与 PTE 的共享争用模拟。地址翻译与原有 CPU/PTE 存储层次保持原实现。

本地 Windows 通过91项旧集成测试、9项布局测试、14项新后端测试及两个独立测试；合成小 trace 验证并行、反压和测量边界，旧模式16组完整JSON相等。服务器磁盘低于守卫，Linux/ASan/UBSan待验收；未启动正式实验。

详细记录：[Stage533 修改与验收](docs/change-log/2026-10-19-stage533-bounded-pim.md)。当前源码：[Stage533 说明](stage533-bounded-pim-v1-source/README.md)。GitHub 同步状态以详细记录末尾为准。

## 2026-10-18 · Stage532 · ChampSim 原生物理布局

数据页和各级页表页改由固定版本 ChampSim `VirtualMemory` 分配，保留 Stage531 修正后的 oracle 和计时路径。旧 trace 可复用，各实验共享固定布局清单。只做构建与小规模验收，没有启动正式大实验。

详细记录：[Stage532 修改与交接](docs/change-log/2026-10-18-stage532-native-layout.md)。本地完整证据位于 `reports/stage532-champsim-layout/`，可移植源码位于 `stage532-champsim-layout-v1-source/`。

## 2026-10-17 · 工作负载与 trace 方法梳理

梳理单请求大模型 prefill/decode、28 层与连续 token、8 次预热和测量窗口；同时记录 BEM 科学负载。检查 Pin 原始虚拟地址、转换器 `VM_MAP` 和自定义 MMU 的关系，识别旧物理布局为人工构造。

本地证据：`reports/workload-summary-20261017/`、`reports/workload-details-20261017/`、`reports/trace-method-audit-20261017/`。

## 2026-10-14 · Stage531 · Perfect PWC 语义修正

有限 PWC 先真实查询并更新 LRU，再补缺失/更深的非叶指针；叶 PTE 仍真实访存。正式两模型复验完成，但完整结果与旧 PWC 一致：单基址 188891740 周期，展开 477305170 周期。不能宣称 LRU 修复解释或消除了展开模型减速。

本地证据：`reports/stage531-pwc-corrected-server/FINAL_PWC_COMPARISON.json` 和 `FINAL_VERIFICATION.json`。这两组属于旧物理布局。

## 2026-10-13 至 14 · Stage525–529 · 大矩阵科学负载与恢复

采用 32768×32768 导体平板静电 BEM/GMRES，BF16 输入、FP32 PIM 累加、CPU double，8 次连续预热加 8 次测量迭代。Stage525 调度状态写入竞争导致中断；Stage526 遇内存守卫；保留失败证据。Stage528 压缩无损宿主统计，Stage529 接管为八核调度，最终两模型共 16 例完成。

旧布局单基址 baseline 188893646 周期，Perfect L1 TLB 187791022 周期，周期减少约 0.584%。它是当前负载/模型的结果，不能外推到所有科学计算。

本地最终证据：`reports/stage529-parallel-bem-server/final-20261014/FINAL_RESULTS.json`。Stage527 未正式启动，不算另一批完成实验。

## 2026-10-11 · Stage524 · 层次 PTE oracle 与 DeepSeek 短窗口

撤回旧固定 4/14/40 周期服务旁路作为“真实层次命中”的解释。新 PTE oracle 保留上层真实命中、目标层返回和普通回填；完成 walk 后填 L1 TLB/STLB。DeepSeek 28 层、8 预热加 8 测量 token 的八组完成。

本地证据：`reports/stage524-hierarchical-oracle-server/`；早期语义问题交接保留在 `reports/handoff-20261011-pte-semantics/`。
