# 2026-11-11：服务器原生MMU配置现场核验

## 用户目标与核验范围

用户询问Stage537实机PMU样本所用服务器的MMU配置。此前已说明原生perf测量采用服务器CPU的实际翻译结构；本次现场读取CPU2的CPUID和Linux页策略，明确可确认的TLB容量、当前页表模式及无法由本次读取确认的walker/内部请求缓冲容量。没有修改模拟器、服务器系统设置或实验基线，没有启动正式实验或补跑旧样本。

先读取当前CHANGELOG、8/16 ChampSim基线记录以及原生Xeon历史记录。历史acceptance.json记录CPU为Xeon674X、family6/model173/stepping1、28核56线程、CPU2及SMT sibling30。现场身份一致；历史结果不依赖本次新解码而被改写。

## 数据来源与方法

- SSH使用已有服务器连接，读取CPU信息、页大小、THP策略、内核版本和perf权限级别，不使用sudo，不读取凭据、主机标识或大输入。
- 在临时目录编译约1KiB的CPUID只读助手，taskset固定CPU2，枚举0、1、7、18H及80000008H。助手及临时目录执行后清理。原始寄存器、助手源码与源码SHA保存在reports/server-mmu-20261111/inventory.json。
- 按Intel CPUID.18H定义解码：ways=EBX[31:16]、sets=ECX，entries=ways×sets，二者没有+1；EDX的sharing ID字段才需要+1。解码及原始文件SHA保存在decoded.json。
- 用当前短生命周期进程在2^48地址hint申请一页匿名私有内存，不使用MAP_FIXED；返回同一高地址，触碰1字节后成功unmap。结合LA57支持，确认当前Linux运行五级页表。该探针只改变自身暂时映射，没有改变系统策略，也没有直接读取特权CR4寄存器。
- 官方解释来源：[Intel SDM CPUID](https://cdrdv2-public.intel.com/812383/253666-sdm-vol-2a.pdf)、[Linux五级页表与高地址mmap规则](https://www.kernel.org/doc/html/v5.18/x86/x86_64/5level-paging.html)。Intel官方搜索内容足以核对字段；直接获取该PDF一次超时、合并版一次超出网页抓取大小，未用第三方参数表补全未知项。

## 当前实际配置

CPU：Intel Xeon674X，family6/model173/stepping1，1插槽、28物理核、56逻辑线程；CPU2的SMT sibling为30。CPUID支持52位物理地址、57位线性地址，PCID/INVPCID可用；当前Linux7.0.0-38-generic、基本页4096B、THP为madvise，预留hugetlb页0，perf_event_paranoid=2。

| CPUID.18H子叶 | 结构 | 支持页大小 | 条目 | 相联度 |
|---|---|---|---:|---|
| 1 | L1指令TLB | 4KiB | 256 | 8路 |
| 2 | L1指令TLB | 2MiB/4MiB | 32 | 8路 |
| 3 | L1 store-only TLB | 4KiB/2MiB/4MiB/1GiB | 16 | 全相联 |
| 4 | L1 load-only TLB | 4KiB | 96 | 6路 |
| 5 | L1 load-only TLB | 2MiB/4MiB | 32 | 4路 |
| 6 | L1 load-only TLB | 1GiB | 8 | 全相联 |
| 7 | L2 unified TLB | 4KiB/2MiB/4MiB | 1024 | 8路 |
| 8 | L2 unified TLB | 4KiB/1GiB | 1024 | 8路 |

以上每项枚举的最大共享逻辑处理器ID数均为2、soft partitioning。容量不能再按SMT线程倍乘，也不能当作每线程独占保证。两项STLB保留各自支持页大小及1024条/8路的结构描述，不在缺乏微架构路由/分配证据时改写为任意页大小均可使用的单一2048项结构。CPUID枚举4MiB能力不表示64位Linux样本采用4MiB页。

## 验收、结论边界及待办

采集时间为2026-11-11 06:14:31 UTC（北京时间14:14:31）。CPUID8项有效TLB结构完成解码，高地址页触碰和释放成功；只进行了配置核验，没有性能门控、新正式结果或资源上限修改。原始记录和解码JSON保留，文件SHA在decoded.json及SHA256SUMS.txt。

walker数量、PTW pending queue容量、L1/STLB翻译MSHR容量、页表位置缓存容量和TLB访问延迟，本次均未确认。CPUID.18H不枚举这些字段，不能把PMU的平均outstanding数量、ChampSim的4个walker或8/16 MSHR填入真实硬件配置。未来如需同构建模，须取得对应硬件资料或另行设计受控微基准；本次没有为此自动启动新实验。

本次五级页表结论仅对当前现场有效，10月28日Stage537样本未保存同类活动页表模式探针，不能倒推当日一定启用五级。既有Stage537样本的4KiB矩阵页证据仍有效，4KiB页和五级页表是不同维度。旧实机结果不能与ChampSim当前8/16基线跨平台混算加速比；当前ChampSim配置仍按自身入口和合同使用，本次不修改。

按项目规则，仅发布本条日志、CHANGELOG入口及小型原始/解码/校验数据；不纳入工作区其他未提交内容或独立Xeon仓库源码。
