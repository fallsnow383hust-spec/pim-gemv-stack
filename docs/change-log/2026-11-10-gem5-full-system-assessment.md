本文同步自独立gem5仓库；相对源码与evidence路径位于`C:/pim_gemv/gem5-extension/`。

# 2026-11-10：gem5 x86 full-system扩展评估

## 用户目标及本次范围

用户在明确现有SE/O3 trace实验和理想PIM数据供给的边界后，要求考虑gem5 full-system模拟。本次完成固定版本源码、官方资料、现有接口和服务器条件核查，形成可执行的分阶段迁移方案。没有下载kernel/disk、编译新二进制或启动FS仿真，FS启动验收和FS性能结果均为0。现有G3的7项通过结果及历史失败保留。

推荐目标是Linux guest内原生可执行GEMV/PIM ROI，使用真实O3执行、OS页表、原生x86翻译起点和显式PIM操作数读取。FS引入OS行为；PIM数据请求、设备位置及带宽/争用仍需独立实现，不能因full_system=True就视为自动完成。

## 已核查的版本与来源

- 固定gem5 v26.0.0.0，提交`fed0e07e930fecf1e73dce94dd44e69a5bf70c46`；现有扩展结果提交`8050d581bc4f51c67b7a67dfa00e369dc4435c56`。
- 本地固定源码归档中的x86_board.py、memory.py、pagetable_walker.cc、tlb.cc及处理器切换实现；相关小文件SHA与行号见evidence/20261110/fs-source-audit.json。
- 当前src/pim/PimEngine.py、pim_engine.cc、pim_cpu_mmu.cc、pim_o3.cc和configs/trace_o3.py。现有运行配置为SEWorkload、Root(full_system=False)，PIM timing_only=True。
- [gem5官方x86 FS教程](https://www.gem5.org/documentation/gem5-stdlib/x86-full-system-tutorial)：kernel/disk workload、CPU切换及KVM不可用时Atomic替代路径。
- [官方M5ops说明](https://www.gem5.org/documentation/general_docs/m5ops/)：workbegin/workend、统计reset/dump及CPU切换；KVM阶段应使用受支持的address形式触发。
- [固定版本原生walker](https://github.com/gem5/gem5/blob/fed0e07e930fecf1e73dce94dd44e69a5bf70c46/src/arch/x86/pagetable_walker.cc#L72)、[原生TLB](https://github.com/gem5/gem5/blob/fed0e07e930fecf1e73dce94dd44e69a5bf70c46/src/arch/x86/tlb.cc#L456)、[X86Board](https://github.com/gem5/gem5/blob/fed0e07e930fecf1e73dce94dd44e69a5bf70c46/src/python/gem5/components/boards/x86_board.py#L377)。

不依赖旧架构支持网页判断当前AVX能力；现有自定义marker只验收了受限寄存器语义，不等于实现完整AVX-512。真实工作负载须逐项核查实际生成的指令。

## 现有实现可复用和必须更改的部分

|部分|FS迁移处理|
|---|---|
|x86 marker、O3异步完成、ROB提交/squash|可复用设计与已有补丁；在guest原生指令流中重新验收，并核对异常、CPU切换和线程生命周期|
|bounded PIM计算/返回/合并|可保留为ideal-data对照；真实数据版本的计算启动须等待对应操作数，不沿用无数据依赖的完成时刻|
|PIM矩阵/向量页覆盖|有效字节和跨页枚举可复用；翻译必须关联发起线程/地址空间，不能再使用固定root和ASID=0|
|CPU翻译|恢复原生x86 MMU作为首个FS参考；现有PimCpuMmu拒绝Execute翻译、使用固定root，不能直接挂给运行Linux的CPU|
|PIM翻译|新增native FS翻译适配器，正确保存CR3/PCID或等效上下文、权限和异常信息；处理失效、进程切换和在途请求，不能读取SE Process软件页表|
|PimEngine构造与fixture|移除对必选SE Process的依赖，将SE fixture初始化与FS执行分离；FS页表由guest Linux建立，不预写固定实验页表|
|PIM数值与数据读取|当前trace路径不读取矩阵/向量内容；需新增有界timing读队列、cache-line粒度返回/合并/重试、操作数缓冲和实际数值计算|
|一致性和排序|选定PIM位置及数据路径，验证CPU先前写入的可见性、同步、结果可见性和fault/squash；不能将PIM数据简单当作普通CPU L1 load|
|六Oracle|当前truth路径以不可变PTE为前提；FS版本须重新验证动态页表、A/D更新、权限及失效，并在原生walker/cache合并中保留CPU/PIM归属，不能直接复用现有强制命中回调|
|旧trace|保留为独立接口/趋势对照；录制的用户态地址/分支流不能代替guest Linux的原生程序执行|

原生walker的start()在已有currStates时排队，且同页coalescing仍有TODO；不能将一个原生walker对象等同当前4个并发walker，也不能假设原生结构已有L1/STLB MSHR4/4。若研究目标要求两级TLB/MSHR，应在原生FS参考通过后显式扩展，并保留OS权限、页表状态更新和失效语义。该扩展另建baseline。

## 推荐实施顺序及验收

|阶段|具体工作|完成条件|
|---|---|---|
|F0：Linux/O3启动|固定kernel、轻量rootfs/initramfs及哈希；小内存guest，Atomic启动，切O3后执行原生用户程序|串口与guest自检通过；切换后指令/数据翻译和PTE计时正常；保存完整配置和退出原因|
|F1：原生FS翻译参考|原生GEMV/跨页小核，4KiB初始页策略；测试mprotect、munmap/remap、权限fault和地址空间隔离|OS处理正确；没有沿用SE软件页表/预知PA；故障和失效后不使用旧翻译|
|F2：FS PIM接口|接入已有marker/O3后端和FS翻译适配器；先保留单独的ideal-data参考|寄存器依赖、PIM fault、取消、CPU store排序和数值小核验收；线程/CPU切换无悬挂引用|
|F3：显式PIM数据流|声明设备位于控制器/通道/内存侧的具体位置；加入矩阵/向量timing读取、有限缓冲、返回和一致性机制|字节覆盖正确；可观察PIM数据读数、队列/带宽和PTE争用；数值对照、反压、回收守恒通过|
|F4：模型代表ROI|原生程序复现目标GEMV尺寸、stride及工作量；先单层后扩展32B代表窗口；再做资源与Oracle扫描|每个定义使用自身FS baseline；冻结页策略、布局、预热、OS状态和设备路由；明确与旧trace工作量的对应及差异|

F1的Linux缺页/失效测试可以先用普通CPU负载，F2接入PIM后必须重复对应的设备请求正确性验收。初版先采用单核/单线程、受控页策略和小数据集；再扩展多线程、共享地址空间和更大工作集。FS模式和全模型覆盖是两个独立维度。

Atomic/KVM快进只用于准备状态，进入测量前切O3并进行显式cache/TLB/数据预热，再在workbegin附近reset统计，workend收集周期。启动时间、快进、预热及结束drain分别记录。不能将fast-forward后的状态自动当作已预热，也不能在KVM下执行会作为普通NOP被忽略的PIM marker后计为PIM工作。

首批实验分开保存三种定义：FS原生CPU/MMU参考、FS PIM ideal-data、FS PIM explicit-data。前一阶段的基线不能直接作为后一阶段Oracle分母；只有相同设备、数据流、OS/页策略和ROI内的baseline/Oracle才直接配对。旧SE七项仍只在原SE合同及已记录协议修复兼容范围内有效。

## 大内存地址映射：固定源码优先于过时注释

官方X86Board API页面和类注释仍写“3GiB”，但本次锁定版本的_setup_memory_ranges()已经实现：超过3GiB时，低RAM [0,3GiB)，其余RAM从4GiB开始，并构造对应E820。memory.py也支持多个不连续范围的稀疏交织。因此不能将旧网页的3GiB限制当成本版本硬上限；也不能只把原SE的连续[0,64GiB)范围直接用于FS。

64GiB容量应验证低3GiB加高61GiB的RAM布局、PCI/MMIO洞、E820、DRAM控制器交织、PA位宽和guest实际可见内存。这里只完成源码核查，**尚未实际启动64GiB guest验证**。guest内存容量也不等于宿主机实际RSS，真实32B工作集仍受宿主机保留线约束。

## 2026-11-10 17:30（北京时间）现场条件

只读检查证据：evidence/20261110/fs-preflight.json。主机可用内存60,217,274,368字节，磁盘可用35,288,166,400字节；保留32GiB后磁盘余量仅928,428,032字节，约0.86GiB。此前开发/正式gem5单元均不在运行。

/dev/kvm存在且CPU有虚拟化标志，但当前SSH用户没有read/write权限；不能宣称KVM可直接使用。第一版可以用Atomic启动，后续如要KVM再单独处理权限和构建能力。检查的项目resources/images/kernels目录及默认gem5缓存目录均不存在；未全面搜索其他用户或服务器磁盘，不能据此断言整台服务器没有可复用镜像。

现有磁盘余量不足以直接引入常见多GiB磁盘镜像及完整FS checkpoint。优先评估体积明确的小型kernel/initramfs方案，或明确新的资源存放/保留策略后再下载；本次不改KVM权限、不删除历史证据、不扩大资源上限。编译若需要仍沿用2作业/8GiB预算，最小原型在既有模拟器资源限制内验证；正式FS资源合同尚未冻结，不能直接套用旧32B运行计划。

## 建议和待办

建议继续FS路线，首先完成F0/F1原生Linux＋O3＋小核，随后F2/F3接入PIM和显式数据流，再进入32B代表ROI。内核镜像兼容性、启动时间、原生ISA覆盖、OS/PIM fault与失效、数据一致性和资源成本都须实测；当前没有可靠证据给出“若干小时完成32B FS”的估计。本次交付是评估及分阶段验收定义，未实现或启动FS。


评估与小型核查证据已同步至独立仓库`codex/gem5-bootstrap`，提交[9b7971ee0e93](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/commit/9b7971ee0e93f8988e6db4f738496b0df5586f01)，远端已独立核验；该记录不是FS启动或性能验收。
