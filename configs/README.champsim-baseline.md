# 后续ChampSim基线参考

2026-11-23 更新。四级使用一个共享 PTW 引擎，最多 4 个活动 walk，PTW MSHR 和 pending 各 4 项。同一物理 PTE 行可以服务多个分别登记的 walk。ITLB/DTLB/STLB MSHR 为 4/8/16，独立 PTE 行数门限关闭。完整 token 的输入区间沿用原合同，正式计时采用当前入口的 MMU 配置及其配对基线。[当前配置](champsim_mmu_4level_shared_ptw_8_16.cfg)

2026-11-16 四路计算更新。当前入口使用 [4 计算组配置](champsim_pipeline_4level_itlb_4compute.json)和[完整 64 层 trace 合同](qwen32b_full64_trace.json)。DTLB/STLB MSHR 为 8/16，独立 ITLB 继续参与共享 STLB/PTW。4 个组各有一个计算位置，队列总量为 32、结果缓冲总量为 4、返回通道为 2。实际并行度通过 computing 峰值和逐周期直方图检查。[实现、功能验收与输入状态](../experiments/pim-four-compute-full64-20261116/README.md)

正式测量目标覆盖连续 64 层及输出阶段，默认使用前一个完整 token 预热，并设置前 1/4 层预热对照。原连续输入与三对结果已经验收。共享 PTW 用同一输入区间重新建立配对基线。[连续 token 验收](../docs/change-log/2026-11-23-mmu-results.md)

2026-11-16 起，ChampSim 与 gem5 的默认汇报范围为 **DTLB MSHR 至少 8 项且 STLB MSHR 至少 16 项**，标准基线为 8/16。两个下限分别判断，8/16、16/32、1088/1088 等配置均可纳入。ITLB MSHR 作为单独参数说明。小于任一下限的原始结果和历史报告归档保留，后续进展、总结及横向比较从符合范围的结果中选取。[用户要求与验证记录](../docs/change-log/2026-11-16-mmu-report-scope.md)

2026-11-13 起，新实验采用[四级取指与数据共享 STLB 配置](champsim_mmu_4level_itlb_8_16.cfg)和[对应 runner](../experiments/champsim-itlb-4level-20261113/README.md)。ITLB 为 128 项、8 路、1 周期、4 项 MSHR，独立查询端口每周期接受 1 项。DTLB 保持 64 项和 8 项 MSHR。两侧共用 STLB 的 16 项 MSHR 及 4 个 walker。同页订阅还要匹配 ASID。PIM 计算在内存侧完成。性能对照需要匹配代码页布局、取指方式和 ROI。下文记录此前数据侧基线。

2026-11-11用户更新：后续机制讨论和新实验默认采用较新的资源配置。入口为[champsim_mmu_baseline_current.json](champsim_mmu_baseline_current.json)。

|资源|2026-11-11 参考|
|---|---:|
|L1 DTLB MSHR|8|
|STLB MSHR|16|
|PTW pending queue|4|
|active walker|4|
|walk发起宽度|1/cycle|
|PTE在途line槽位|4|

四级使用[champsim_mmu_4level_8_16.cfg](champsim_mmu_4level_8_16.cfg)，五级使用[champsim_mmu_5level_8_16.cfg](champsim_mmu_5level_8_16.cfg)。页表级数由对应二进制/合同显式选择，MSHR更新不自动将四级变为五级。

来源是既有五级批次使用的8/16资源，源于用户此前提供的CROSS列参数，仅采用其中的MSHR值，不声称完整CROSS复现。五级cfg逐字节复用已完成批次的mmu5.cfg；四级cfg从旧mmu4.cfg只修改l1_mshrs和stlb_mshrs，其他参数不变。完整来源与SHA在入口JSON中。

通用四级JSON `xeon6_mmu_baseline.json`的数据侧两级MSHR也已更新为8/16，保持ITLB MSHR及其他既有字段。库的`Config{}`默认值、冻结source/reference和历史测试仍可能保留4/4；新增baseline应显式加载当前cfg，不能从这些兼容默认值猜测当前实验基线。较旧公开Stage2传输器/库版本是否支持该cfg仍须按相应版本核验。

在此前仅数据侧接入的配置中，L1与STLB MSHR均持有至翻译完成，因而来自数据侧、到达STLB的不同VPN操作数上界为min(8,16)=8。该推导不覆盖取指侧。新配置另有4项ITLB MSHR；在普通需求路径上，I/D两侧到达共享STLB的不同未完成页数上界为min(4+8,16)=12，同页合并、端口和其他资源都会影响实际占用。不能用配置上限推定瓶颈。

旧4/4以及16/16/1专项微测试和旧正式结果保留原定义；不用于计算8/16新基线的加速比。旧五级本来就是8/16，配置相同仍不自动证明其源码版本、布局、输入和窗口与未来机制实验可直接比较。每项新对照须同时匹配这些条件。本次更新不启动、恢复或补跑正式实验，不修改宿主资源上限。
