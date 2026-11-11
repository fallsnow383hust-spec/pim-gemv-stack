# ChampSim MMU邻域页表遍历合并原型

**2026-11-11基线参考更新：** 后续默认使用L1/STLB MSHR **8/16**、PTW pending queue4、walker4，入口见[当前基线](../../configs/champsim_mmu_baseline_current.json)。下文4/4/4及16/16/1为已保存的历史/专项微测试条件，不能作为新基线的结果或瓶颈结论。

这份原型将MICRO 2018论文的“返回PTE cacheline更新尚未领取walker的请求”移植到项目接入ChampSim的有限资源MMU。不是gem5改动，也不是完整GPU/IOMMU复现。默认关闭；代码位于独立实验目录，原canonical工作区的既有未提交改动、旧冻结二进制、布局和正式结果保留。

论文：Neighborhood-Aware Address Translation for Irregular GPU Applications，DOI `10.1109/MICRO.2018.00036`。重点核对原PDF第6–7页（印刷页357–358），图7/8和IV-A/IV-B。原文不上传仓库。BASE.json记录用户提供文件的SHA和来源；reference/保存已逐文件核验的项目四/五级MMU快照，用于独立复现，不能把本地dirty源码或移动分支当成原正式二进制。

## 我们从哪里扫描

当前实验使用的是本项目MMU，通过MemoryPort接入ChampSim CACHE/DRAM，并非stock ChampSim PTW。因此不能直接照搬IOMMU的结构名。

|现有记录|含义|本原型的角色|
|---|---|---|
|PTWQueueWait|持有L1/STLB MSHR，等待入队仲裁或PTW pending queue空位|候选；尚未占walker|
|WalkWait|已经进入有限PTW pending queue，等待walker|候选；最直接对应论文IOMMU buffer|
|PSCProbe / MemoryWait / MemoryPending|已占walker的进度、VA、ASID、当前level|复用为论文PWST的信息来源|
|memory_.consumers|已推进到PTE发起阶段的在途同物理cacheline访问|保留原有合并，不代替新的pending扫描|
|L1Wait/L1Miss/STWait/STProbe/STMiss等|更前级、尚未获得相应资源的请求|不作为本原型候选；ingress不是额外的大IOMMU buffer|

实现通过state_ids_选出两类候选，实际匹配只触及已持有STLB MSHR的未启动操作，不扫描未来trace、已完成结果或输出诊断日志。一个操作可能包含多个同VPN waiters，扫描的是不同VPN的操作记录；权限和offset仍对每个waiter分别完成。

四级原配置的L1 MSHR/STLB MSHR/walker都是4项。自然调度下，4个walker占满时可能已用完所有可启动操作；不能只看PTW queue容量4或ingress1088便认定有大量候选。不过CL调度会主动暂缓相邻请求领取walker，留下最多3个其他不同VPN操作供一个leader更新，因此也不能断言“4/4/4完全无法合并”。要扩大不同VPN候选池，需要明确改变MSHR容量或设计资源所有权解耦；只扩大PTW queue不会绕开前面的MSHR上限。

上述4项限制只适用于旧配置。按当前8/16资源，沿用本模型两级MSHR持有到完成的规则，STLB阶段不同VPN操作的容量上界为min(8,16)=8。已有4个active walker时最多另外4个未启动操作；若CL主动只启动1个leader，最多另外7个候选，可能分布在4项pending queue和队外的PTWQueueWait中。这是配置下的理论上界，不能当作实测候选数或排队瓶颈；需要在8/16新基线上另外核验。

## 论文机制及对应实现

论文不是要求排队请求已经执行到与walker相同的level。排队请求尚未启动；同一上下文和VA neighborhood证明其对应PTE就在已返回的line中，因此可以保存部分进度，甚至直接完成叶层翻译。

|当前读取层级|4KiB基础页、8B PTE、64B line对应的VA neighborhood|
|---|---|
|L1|32KiB对齐区域|
|L2|16MiB对齐区域|
|L3|8GiB对齐区域|
|L4|4TiB对齐区域|
|L5（本项目扩展验证）|2PiB对齐区域|

匹配键是同ASID、同层级对应的VA前缀；本模型的root在首次submit后冻结，因此ASID唯一确定该页表上下文。有已保存cursor时还核查其物理PTE line一致，且禁止把更深进度回退到较浅level。动态页表/失效代际不在原ChampSim模型范围，不能把此原型当作OS shootdown或FS验证。

- PL/PA：复用Operation.level（**下一次应读的level**）和table（下一页表页物理基址），增加neighbor_progress有效位。不能把论文图中的PL编码与本模型next-level编码直接混用。
- CL：从有限活动walker和仍有效的返回扫描记录重算，调度器跳过可由现有provider服务的排队请求。provider结束/故障或扫描结束后不留下永久CL。
- 返回时保存真实已完成line的8个Descriptor及provider元数据。逐项读取候选自己的PTE；不能把leader的下一层指针、PA或权限复制给所有邻居。
- nonleaf只更新候选进度；leaf进入原FillWait，经原fill_ports完成和释放MSHR，不重新申请walker；缺失条目按自己的故障完成，权限继续按各waiter检查。
- 部分合并后领取walker从已保存进度继续。真实PWC仍按原延迟查询，但较浅的PWC命中不能覆盖更深cursor；不为每个follower额外安装PWC条目。
- MemoryPending的其他active walk不被新扫描擅自改写；它们仍走原有在途物理line合并和正常响应，避免重复推进或悬空包。

新增扫描默认延迟1周期、每周期检查/更新1个候选，可配置scan_width。返回line保留到该次有限扫描结束，和在途line共同占用memory_slots，未腾出槽位就不给新的PTE事务无条件放行。每个候选快照最多stlb_mshrs项、每个provider组最多walkers项，没有无限返回缓冲或全ingress零周期广播。CL比较采用有限walker表组合匹配；RTL端口/面积/布线成本尚未综合。

```cpp
// 在接入此变体MMU的调用点显式启用；旧三参数调用默认保持关闭。
pim::mmu::NeighborhoodConfig n;
n.enabled = true;
n.scan_width = 1;
n.scan_latency = 1;
pim::mmu::Model mmu(config, memory_port, prefetch, n);
```

本原型作用于共享MMU中的CPU/PIM请求，不是PIM专属Oracle。为隔离机制，启用时拒绝与预取和既有六Oracle混合。暂未把新开关接入旧正式runner的JSON profile，也未将变体替换到正式二进制；目前完成的是同一MMU模块的可编译接入与协议验收。

## 复现与结果

Linux端：

```sh
python3 -B prepare_variant.py --output /absolute/new/variant
cmake -S /absolute/new/variant -B /absolute/new/build -DCMAKE_BUILD_TYPE=Release
cmake --build /absolute/new/build -j2
ctest --test-dir /absolute/new/build --output-on-failure
```

准备器严格验证reference字节SHA后生成接入后的mmu.h/mmu.cc、neighborhood.cc及统一补丁。neighborhood.patch是实际通过门控的MMU接入改动，使用前须同时加入neighborhood.cc构建，不能把补丁直接覆盖到不同版本/dirty canonical目录。

正式证据以evidence中的最后验收回执为准。旧83项四级测试在未修改reference和新模块默认关闭两种构建中分别执行，并要求stdout逐字节一致。新增门控检查：自有PTE/PA、部分合并恢复、4/4/4真实候选范围、ASID、各自权限/缺页、faulting leader、混合大页/非叶、有限扫描、外部响应前禁止推进、拒收/乱序/随机地址独立PA oracle，以及五级高VA。

v3的机制门控已通过；随后v4只调整五级专用测试的注册位置，避免四级将未执行的空分支算作通过，MMU实现不变。最终计数及SHA见v4-final.json。v1因新测试循环缩进触发-Werror失败；v2误把含三元素PWC数组断言的四级旧测试编成五级，编译失败。旧测试期望未被修改，v3/v4恢复四级旧回归并独立运行五级新增协议门控。所有失败源、构建日志和回执保留。

最终v4验收通过：四级新协议11/11、五级12/12；原版/默认关闭各83/83，stdout逐字节一致，MMU资源全部释放，服务已结束。每个新测试都含独立映射/权限或明确周期/流量守恒断言；随机门控覆盖12组种子。汇总见[RESULTS.json](RESULTS.json)，完整证据见[evidence/neighborhood-ptw-20261111-v4-final.json](evidence/neighborhood-ptw-20261111-v4-final.json)。

以下是8个已知相邻4KiB页的**合成MMU微测试**，没有O3、真实cache或DRAM，不是模型ROI性能：

|相同资源下关闭/启用|walker启动|逻辑PTE请求|后端line事务|完成周期|
|---|---|---|---|---|
|四级，16个两级MSHR/1 walker，关闭|8|11|11|160|
|同上，启用|1|4|4|69|
|四级，4个两级MSHR/4 walker，关闭|8|20|5|89|
|同上，启用|2|5|5|89|
|五级，4个两级MSHR/4 walker，关闭|8|24|6|101|
|同上，启用|2|6|6|101|

4/4/4下候选峰值3，未将ingress请求当作免费候选。逻辑PTE请求下降但事务/周期不变，说明已有活动walk同line合并已减少物理请求；不能从“少启动walker/少发逻辑请求”直接推出加速。扫描延迟也有成本：四级scan_width=1/8的专门fixture是38/29周期。

后续若评估模型收益，应先将开关接到同版本ChampSim runner，以相同配置/布局/窗口做新baseline对照，分开统计逻辑PTE访问、MMU line事务、cache hit/miss和DRAM读取；先保留4/4/4，再单独做资源容量因素。旧32B或五级正式结果不作本原型的性能分母。
