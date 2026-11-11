# 后续ChampSim基线参考

2026-11-11用户更新：后续机制讨论和新实验默认采用较新的资源配置。入口为[champsim_mmu_baseline_current.json](champsim_mmu_baseline_current.json)。

|资源|当前参考|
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

在当前接入ChampSim的MMU中，L1与STLB MSHR均持有至翻译完成，因此STLB阶段不同VPN操作总数的配置上界为min(8,16)=8。4个walker活跃时最多另有4个未启动操作；CL保留1个leader时最多另有7个候选，可分布在pending queue和队外等待入队记录中。上述上界不等于实测占用，不据此预判L1/STLB MSHR或walker是实际瓶颈。

旧4/4以及16/16/1专项微测试和旧正式结果保留原定义；不用于计算8/16新基线的加速比。旧五级本来就是8/16，配置相同仍不自动证明其源码版本、布局、输入和窗口与未来机制实验可直接比较。每项新对照须同时匹配这些条件。本次更新不启动、恢复或补跑正式实验，不修改宿主资源上限。
