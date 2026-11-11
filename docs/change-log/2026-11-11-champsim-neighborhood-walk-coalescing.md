# 2026-11-11：ChampSim页表遍历的邻域合并与可扫描缓冲映射

用户要求参照MICRO 2018 Neighborhood-Aware Address Translation for Irregular GPU Applications，将PTE cacheline返回时推进其他待遍历请求的思想移植到现有实现；本次仅限ChampSim，并明确回答其IOMMU buffer对应本项目的哪部分。已阅读原文、核对PDF第6–7页图7/8及IV-A/IV-B，论文DOI 10.1109/MICRO.2018.00036；用户原PDF只读，SHA/路径见experiments/neighborhood-ptw-20261111/BASE.json，不上传论文全文。

## 当前结构与关键结论

本项目使用独立有限资源MMU接入实际ChampSim O3/CACHE/DRAM，不是stock ChampSim PTW。因此论文IOMMU buffer最直接对应WalkWait（PTW pending queue）；PTWQueueWait也保存了STLB MSHR内已确认miss但尚未进入pending queue的请求，可以共同作为未领取walker候选。PSCProbe、MemoryWait、MemoryPending中的活动walker VA/ASID/level则提供PWST信息。软件operations_是所有阶段容器，不能整表当成额外硬件候选；ingress1088、未得到MSHR的L1Miss/STMiss不是免费IOMMU buffer。

原4/4/4配置中，L1/STLB MSHR各4、walker4；扩大PTW queue不自动绕开MSHR。CL调度可以暂缓相邻请求领取walker，主动留下最多3个其他不同VPN候选，因此也不能把自然队列不拥堵理解为永远没有邻域机会。原代码已经具备同4KiB VPN请求合并，以及活动walk走到PTE发起阶段的同物理cacheline合并；论文新增的是**给未启动walk保存/推进进度并避免其重复占walker**，不是简单重复已有merge_memory_lines。

排队请求没有必要已经实际走到provider的level。相同上下文和对应VA neighborhood证明祖先路径及目标PTE line的关系；4KiB/8B/64B下L1/L2/L3/L4 neighborhood分别为32KiB/16MiB/8GiB/4TiB。读取邻居自己的PTE：上层保存其下一层指针，叶层走正常FillWait，不能复制leader的物理页号/权限。详细状态表、算法及复现见experiments/neighborhood-ptw-20261111/README.md。

## 本次实现及版本来源

在experiments/neighborhood-ptw-20261111建立独立模块原型，默认关闭；原canonical目录已有其他未提交修改，本次未覆盖或混入提交。reference保存已核验四/五级冻结MMU源码，来自reports/four-route-resume-20261108/pt5/source/native/mmu；mmu.h SHA179d1a8b...、mmu.cc SHA f2acd7b6...，完整值和所有其他输入SHA见BASE.json。旧32B/五级布局、源文件、正式二进制、结果不变，大trace/GGUF未读取或重新hash。gem5目录未修改。

neighborhood.cc复用Operation.level/table及有限MSHR记录，增加有效位；以活动walker记录和有限返回扫描记录重算CL。prepare_variant.py生成可复核mmu.h/mmu.cc接入改动，实际neighborhood.patch SHA `36e5e1d098e07279e34c693c7f7db9e5784b6db8f44c50fe79493abdea25ee6d`。部分合并后领取walker保留进度，较浅PWC命中不覆盖较深cursor；不额外为每个follower填PWC。完成仍走原fill_ports、每waiter权限/offset及MSHR释放，active MemoryPending请求不被新扫描擅自推进。

扫描默认延迟1周期、每周期1项；返回64B保存8个Descriptor，只有真实响应事件后才读取和使用。候选快照至多stlb_mshrs个操作，返回扫描和在途事务共同占memory_slots，满时保持反压。使用ASID及当前冻结root语义做上下文隔离，known cursor另核验物理line，禁止回退和重复完成；原模型没有动态OS页表/失效代际，本次不声称支持它们。CL比较按有限walker表组合匹配，未做RTL综合。共享CPU/PIM作用域，不称作PIM-only Oracle；启用时拒绝预取/Oracle混合。

## 开发门控、失败与修正

开发构建2 jobs/CPU200%/MemoryMax8GiB/无swap/禁止core；单测试进程地址空间上限1GiB，宿主内存/磁盘各保留32GiB，整批900秒保护。本次只编译小模块并执行协议门控，无正式实验和后台监测部署。

v1为新测试循环缩进触发-Werror，核心库可编译但未通过整批构建。v2误把四级旧测试中硬编码三元素PWC数组的断言编成五级，数组类型不匹配；没有更改旧测试的期望来获得通过。v3将原83项回归保持四级，五级独立执行新增协议用例，全部通过且关闭模式stdout与原版逐字节一致。v4仅将编译期条件移至五级专用测试的注册处，四级不再把未执行空分支计为PASS，机制源码不变；最终结果与SHA追加于下。各版本不可覆盖，evidence保存启动、失败及最终回执。

新增验证包括不同PTE返回不同PA、完全/部分合并、同ASID约束、各自权限和缺页、leader故障不污染相邻映射、混合大页/非叶、scan带宽成本、响应前不使用PTE、反压与乱序响应、12组随机地址独立PA oracle、五级高地址。独立随机测试使用预先给定的映射和权限计算期望，不以被测walker输出当oracle。

## 已观察到的微测试结果及边界

8个相邻4KiB页、相同配置关闭/启用的比较：

|四级资源|模式|walker启动|逻辑PTE请求|line事务|完成周期|
|---|---|---:|---:|---:|---:|
|L1/STLB MSHR16/16、walker1|关闭|8|11|11|160|
|相同资源|开启|1|4|4|69|
|L1/STLB MSHR4/4、walker4|关闭|8|20|5|89|
|相同资源|开启|2|5|5|89|

四级4/4/4候选峰值3；逻辑请求与walker减少，但因基线已有同line合并，line事务及周期没有下降。五级4/4/4同样从8次启动/24逻辑PTE变成2次/6次，事务仍6、周期仍101。保留零收益，不能拿16/16/1的结果冒充原配置收益。scan_width1/8专门fixture四级38/29周期，扫描不是免费广播。

上述都是固定后端延迟的独立MMU合成小核，另有手动异步MemoryPort协议用例；没有实际O3/cache/DRAM性能验收，也没有模型trace/32B ROI。不把line事务称为DRAM读，不使用旧正式结果计算新机制加速比。原型尚未接入旧正式runner的JSON开关/正式二进制，后续应在同版本runner与同布局窗口建立新对照，再判断是否值得设计MSHR解耦或容量调整。

## 最终现场验收及交接

neighborhood-ptw-20261111-v4正常退出，accepted=true；service inactive/MainPID0。原版四级83/83，新模块关闭时四级83/83且stdout与原版逐字节相同；新功能四级11/11、五级12/12有效用例通过。v4与v3所有微测试metrics逐项相同，未为通过测试改变机制或结果。不是合计189个独立性能实验，83项基线/回归是同一测试集合分别执行。

v4共43次资源采样，最低可用内存56,926,142,464字节、最低磁盘34,547,363,840字节，均高于32GiB；没有扩大资源上限。二进制neighborhood4 SHA `e9cf508c3958228412a78d1a12d4660ccfed8962ec1013cfea39ac06a455a643`，neighborhood5 SHA `cfefc3d72c93b4679edb6a4b90e0aa8997c4a1819273dac0e5f91eff8fec9f05`；生成mmu.cc SHA `221a65313c0d02d546c3e24c5eaca6b7765e748f3df249b4bee1f79a0be9cba0`。源码包、补丁、全部二进制SHA以及逐项命令/输出/资源见experiments/neighborhood-ptw-20261111/RESULTS.json和evidence/neighborhood-ptw-20261111-v4-final.json。

收尾仅提交本任务独立目录和日志/索引到新的codex分支，未暂存主工作区其他源码修改；GitHub同步回执另存本地reports/champsim-neighborhood-20261111/PUBLICATION.json。原正式实验均不恢复或重跑。

## 同日追加更正：后续基线参考改为8/16

用户明确要求后续基线采用之前较新的、更大STLB MSHR配置。当前参考更新为L1 DTLB MSHR8、STLB MSHR16、PTW pending queue4、walker4、walk发起1/cycle，来源为既有五级批次采用的资源参数。入口configs/champsim_mmu_baseline_current.json，细节见2026-11-11-champsim-baseline-mshr8-16.md。

本文原4/4/4小核及其“最多3个其他不同VPN候选”仅是历史配置结果，不再作为后续默认前提或对8/16基线的瓶颈判断；16/16/1是专项小核，也不冒充当前默认资源。原数据和负/零收益保留，不改写成新配置结果。本次只更新配置参考与说明，未重跑正式实验。
