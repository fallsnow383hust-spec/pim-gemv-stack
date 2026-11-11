# 2026-11-11：后续ChampSim基线参考更新为L1/STLB MSHR 8/16

## 用户目标和更正

用户要求更新“更根本的容量限制是前面的4项MSHR”这一默认前提：以后基线参考之前较新的、更大STLB MSHR配置。已核对experiments/pt5-oracle-20261107/prepare_campaign.py及reports/four-route-resume-20261108/pt5/mmu5.cfg，实际为L1 DTLB MSHR8、STLB MSHR16、PTW pending queue4、walker4、walk发起1/cycle。原五级批次已经使用该资源并完成168/168；并非本次重新测得。

本次将8/16设为后续ChampSim分析和新实验的默认资源参考。旧4/4限定为历史配置，不能继续作为当前基线前提；资源大小本身也不是瓶颈证据。此更新不表示自动将四级改为五级，不修改旧正式合同或默认启动任务。

## 修改前后与配置来源

- configs/xeon6_mmu_baseline.json：仅将数据侧l1_dtlb.mshrs由4改为8、stlb.mshrs由4改为16。L1 ITLB及其他已有字段保留；本文件主工作区原有其他未提交差异不随本任务打包提交。
- configs/champsim_mmu_baseline_current.json：新增可查询的当前基线选择入口，记录资源表、四/五级路径、来源、完整SHA和比较规则。
- configs/champsim_mmu_4level_8_16.cfg：从既有四级mmu4.cfg只改两项MSHR，其他字段逐项相同。SHA256 `378838f4a2efd209a67faad051889438cf15243a88cfa9b4c2cc8e659e9b215a`。
- configs/champsim_mmu_5level_8_16.cfg：逐字节复用既有五级mmu5.cfg。SHA256 `8d04b4327c5e2e358d2a6ef2ca69cb5d5af125dde711bd944e876ccc8cf8d80a`。
- AGENTS.md、configs/README.champsim-baseline.md和邻域原型README：明确后续按8/16分析、新实验显式加载当前cfg；C++冻结Config{}及历史用例仍可能为4/4，不从其默认值推断当前基线。原邻域日志追加有日期更正，不覆盖旧实验数据。

较新的MSHR值沿用用户此前提供的CROSS列；不宣称全部CROSS参数或真实Xeon硬件结构已被复现。TLB仍64/1536、4/6路；pending4/walker4、PTE槽位4，源cfg中端口、页策略参数和其他字段不变。页表级数与布局仍由实验合同选择；四/五级cfg由编译期级数匹配的当前研究MMU读取。

## 验证与范围

使用现有pimstack.mmu_stage2.native_config导出更新后的本地通用JSON，与新四级cfg的完整键值集合逐项一致；核对四级相对旧cfg恰好只有两项MSHR变化，五级文件保持源字节，四/五级之间只差PML5层参数。JSON声明的配置SHA亦与文件一致。验证结果在reports/champsim-baseline-20261111/validation.json；其中canonical_json_sha256是本地主工作区版本，不等于旧公开工作区其他未提交配置字段也已全部同步。

这是配置/参考规则验收，没有重新编译模拟器、重跑模型、启动正式矩阵、执行新的性能实验或增加宿主资源上限。既有邻域23项协议门控和83项默认关闭回归属于前次原型验收，本次不将其改记为8/16新配置性能结果。旧冻结源码/二进制、trace、GGUF、布局和结果未修改，大输入未扫描/复制/hash。

## 后续分析应采用的边界

当前模型两级MSHR都持有到完成，因此8/16下STLB阶段不同VPN操作容量上界为min(8,16)=8，不是旧4项，也不是直接16项。4个walker都活跃时，最多另外4个未启动操作；若邻域CL调度只让1个leader活跃，最多另外7个候选，其中pending queue最多4个，其余可在PTWQueueWait。实际数量与排队瓶颈仍须读取新配置的占用、满槽等待、PTE事务和关键路径统计，不预先归因。

旧4/4结果只能用于历史比较，不能作8/16新对照的性能分母。旧五级虽本来使用8/16，未来比较仍须同时匹配页表级数、物理布局、输入、预热/测量窗口、源码和Oracle定义，不能只看MSHR数量相同。以后新baseline/机制实验以入口JSON指定的完整cfg和自身匹配基线为准。

本次只通过普通commit/push提交上述任务相关差异；GitHub同步回执另存reports/champsim-baseline-20261111/PUBLICATION.json，不把主工作区其他修改混入。
