本文同步自独立gem5仓库；相对源码与evidence路径位于`C:/pim_gemv/gem5-extension/`。

# 2026-11-10：实际MMU配置、六Oracle干预及与ChampSim的差异

## 用户问题与本次结论

用户询问gem5 MMU实验实际配置、Oracle做了什么，以及为何与ChampSim结果不同。本次读取已完成正式实验保存的config.ini、固定源码和两边同一layer-001/warm1结果，新增只读比较工具。没有修改MMU/Oracle实现、运行配置、输入或性能基线，没有启动或重跑实验。

结论：已对齐原逻辑ROI及主要容量数字，尚未对齐全部MMU入口/阶段时序、请求提交接口、CPU访存拆分和内存系统。差异主要集中在L1 Oracle；不能把当前1.552×解释成gem5原生FS MMU独立复现了旧模型，或已证明某个硬件机制有35.57%收益。原SE七项结果继续作为该冻结研究模型内部的对照，因果分解尚未完成。

## 来源、版本及实际配置核验

- 上游gem5 v26.0.0.0，`fed0e07e930fecf1e73dce94dd44e69a5bf70c46`。G3源码冻结58e2798058483d13f2f1ae260d361b2f9a78d4c9；Oracle驱逐协议修复5f79a987a7075a24f09cd3e188ab2b71faf2fbd8；完整结果记录8050d581bc4f51c67b7a67dfa00e369dc4435c56。
- 两个gem5二进制SHA256分别6c33f1c27204f150734c0d6f759b149ede04200599935231e624da4ff9be4486、9ea6b72803487e15fd3e6cf41d8f85a235f1076434ec4041b9ba37311a36ed01。仅两个失败的PTE Oracle使用协议修复版；旧5项复用依据见2026-11-10-first-original-roi.md。
- ChampSim项目扩展的已验收二进制SHA256为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3。使用reference/qwen32b.json及原accepted metrics/output/config，不从当前dirty源码默认参数推断运行配置。
- evidence/20261110/g3-runtime-config-audit.json保存服务器v1/none及v2/pte_l2的实际config.ini相关节、原文件SHA；两者MMU配置一致。配置核验不依据历史PID，也没有运行新仿真。
- evidence/20261110/g3-champsim-comparison.json由tools/compare_original_roi.py读取已保存结果生成，包含小型来源文件SHA、分母验证、同ROI逻辑工作核对及计数边界。

## gem5当前实际配置

当前采用SE容器内的trace驱动O3，Root(full_system=False)；CPU数据翻译和PIM翻译进入自定义PimMmu，不是gem5原生x86 FS TLB/walker。没有指令TLB计时，取指和记录分支路径理想化。

|项目|实际设置|
|---|---|
|频率/CPU|2GHz；O3宽度4、ROB192、IQ64、LQ/SQ各64|
|分页|四级、4KiB、8B PTE；预置A/D、不可变页表；无OS管理的缺页、动态失效或大页|
|L1 TLB|64项、4路、LRU、1周期；每周期最多4次入口处理|
|STLB|1536项、6路、LRU、8周期；每周期最多1次探测|
|TLB MSHR|L1为4、STLB为4；正常L1 miss占用L1 MSHR直至完成，同页合并最多32个等待者|
|PTW|待处理队列4、活动walker4；每周期最多启动1个walk、发起1次PTE读取|
|翻译完成|每周期最多1个占用后端操作的完成/回填；包括STLB命中返回路径|
|PWC|上层三级位置缓存2/4/32项，分别2/4/4路；查询延迟2周期；先申请walker再查询PWC|
|入口|1088项FIFO；这里限制待处理入口队列，不是旧模型相同名称的总outstanding计数|
|提交适配|PIM全局最多2个页翻译请求/周期；CPU适配器pending256、retry_ticks500；二者共用上述MMU入口和查询带宽|
|数据cache|L1D48KiB/12路、L2 2MiB/16路、LLC16MiB/16路；MSHR16/32/64、每MSHR最多32目标；tag/data latency分别4/14/40，response latency为1；端到端延迟还包含互连、排队等|
|DRAM|两个DDR4_2400_16x4控制器，总64GiB、64B通道交织；原生gem5控制器时序/调度|
|PIM后端|全局64项，2组、每组队列16/返回槽2，计算延迟和间隔96周期；2条抽象返回通道、128B/10周期，合并4周期/II1|
|PIM操作数|有效矩阵/向量字节覆盖的所有独立4KiB页都翻译；矩阵/向量内容不产生真实计时数据读流量，数据供给理想化|

L1/STLB MSHR、walker、cache MSHR属于不同资源；配置数字相等不使它们可以互换。已知末级位置的PIM miss当前仍经过walker，尚未实现MSHR直接发出叶PTE的分流方案。

## 六Oracle实际改变的内容

每个Oracle仅选择一个干预点；CPU-only翻译不直接强制命中。CPU/PIM共享TLB、cache及合并事务，因此CPU仍可间接受益。正确PTE/映射仍从冻结页表取得并检查权限；Oracle的functional truth读取不计入计时PTE/DRAM带宽，不能把oracleReads当作真实DRAM读数。

|配置|具体干预|保留的限制|
|---|---|---|
|none|真实L1/STLB/PWC探测，实际PTE timing请求|全部有限资源；oracleReads=0|
|PIM L1 Oracle|PIM自然L1 miss在L1处理点直接取得正确映射并完成，不分配该请求的下游MSHR/PTW|入口等待、L1处理宽度和查询延迟；CPU普通翻译|
|PIM STLB Oracle|PIM-bearing请求在STLB自然miss时视作正确命中，再经完成阶段回填|L1 miss/MSHR等待、STLB探测和完成带宽；不进入PIM页表walk|
|PIM PWC Oracle|先取得walker，经过PWC延迟后直接获得末级页表位置|仍读取叶PTE；TLB MSHR、walker、PTE cache/DRAM路径保留|
|PTE L1D Oracle|PIM所属的必要PTE读取最迟在L1D按该层服务延迟返回|翻译数量与TLB/PTW路径、目标cache端口/返回限制保留|
|PTE L2 Oracle|保留L1D自然命中；到达L2的PIM PTE miss在L2返回|上层访问/排队/未完成请求；目标层服务延迟|
|PTE LLC Oracle|保留L1D/L2自然命中；到达LLC的PIM PTE miss在LLC返回|同上；无需再等待其下DRAM数据服务|

三个PTE Oracle覆盖实际需要读取的PTE，而非只对叶PTE生效；上层PWC已跳过的PTE仍不会凭空产生读取。目标层tag miss时供给正确行数据，但不插入目标层真实tag；上层cache按正常返回填充。有限来源登记处理对应CleanEvict，不增加未完成读取槽。它们不是把全部CPU/PIM内存访问变成零延迟。

## 同一个原ROI的结果对照

两边均为layer-001/warm1，原预热19,027,196条逻辑指令，测量8,094,371条、476,160条PIM。ChampSim自身基线29,643,679周期；gem5自身基线40,214,982周期。下表各百分比都使用各自的基线，**没有跨模拟器分母计算**。

|Oracle|ChampSim周期减少|gem5周期减少|
|---|---:|---:|
|L1 TLB|6.0723%|35.5654%|
|STLB|5.9274%|6.6535%|
|PWC|0.0117%|0.0193%|
|PTE L1D|5.7630%|5.5104%|
|PTE L2|5.2899%|5.0610%|
|PTE LLC|3.5212%|3.5530%|

最大差异是L1 Oracle；不能笼统说全部Oracle都严重不一致。两个L1 Oracle绝对周期分别27,843,622与25,912,343，而两个基线相差较大；这提示应优先检查正常L1 miss/入口/依赖时序，不能据此直接归因某个单独模块。

## 能证实什么，尚不能定量归因什么

已保存的测量计数显示：

|指标|ChampSim|gem5|
|---|---:|---:|
|PTE逻辑读取|244,599|244,589|
|PIM页翻译请求|15,721,856|15,722,648|
|CPU翻译请求|1,095,389|1,364,167|

PTE逻辑读取几乎相同，因此不能用“gem5多做了大量页表遍历”解释35.57%。这里是walker逻辑PTE读数，不是DRAM transaction；旧MMU可先合并PTE行，gem5还会在原生cache MSHR合并，不能把两级计数混用。

gem5基线l1Blocked=37,103,126，L1 Oracle时为0，STLB Oracle时仍为34,455,272。baseline walkerCapacityWait=0、walkPortWait=0，即使活动walker峰值为4，也没有观测到该测量窗口的walker入口容量等待。L1 Oracle同时绕过了STLB访问、L1 miss MSHR分配及相关队头阻塞，不只是减少PTE读取；STLB Oracle仍保留前级路径。

在gem5中，累加器就绪前已启动计算的PIM计数由基线24变成L1 Oracle的144,904。这说明翻译完成时刻还改变了计算/依赖重叠；它是执行时序变化的证据，不能单独当作加速来源的定量分解。

### 已确认的实现差异

1. **MMU入口与阶段语义**：当前gem5按FIFO顺序处理，队头miss无法合并且4项L1 MSHR已满时break，停止本周期后续入口处理，后方可能命中的请求也无法探测。旧项目MMU将L1Wait探测和L1Miss等待分开。gem5还把STLB命中经有限Fill阶段完成；旧MMU的STProbe命中直接finish。这些控制流可改变命中时刻、合并和MSHR占用。
2. **提交带宽与仲裁**：旧正式输出明确CPU/PIM共享4个DTLB提交槽/周期；gem5 PIM独立限2/周期，CPU另有适配队列，最后共同进入MMU的4宽入口。它们不是同一套请求调度。
3. **页请求顺序及CPU微操作**：当前gem5 PIM用排序后的唯一页集合；Stage537 full_pages变换保留矩阵/向量footprint首次出现顺序。gem5将CPU多访存/跨64B访问拆成串联微操作，O3还可能重放；CPU翻译请求数已明显不同。这里改变的是请求流，逻辑退休工作量相同不代表底层请求字面相同。
4. **尚未移植的旧阶段**：旧64项PB及2周期探测阶段、旧仲裁/需求配额、MMU内部4项PTE行事务表没有逐项复刻。当前依靠原生cache的合并、队列和内存控制器；预取在两边均关闭，不能说PB缺失等于丢掉了已启用的预取收益。
5. **Oracle细节**：L1/STLB都先自然探测再强制缺失映射，但当前PWC Oracle直接取得上层定位，没有复刻旧实现对三级有限PWC逐级探测/LRU更新的全部副作用。目标cache的具体排队/返回和tag策略也应单独核对，不能仅因名称相同视为完全等价。
6. **PA布局和内存系统**：旧布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81，新布局SHAcd33a4596bc906d3f7fa0f2395fa484df93b808741eb6d941e84fef8276a5e55；CPU流水线、cache端口/替换/填充及DDR4时序不同。PA差异影响cache/DRAM分布；L1/STLB按VA页号索引，不能把PA改变直接说成TLB索引改变。

旧MMU控制流核查采用冻结Stage534源码及Stage537 prepare_source变换脚本，并结合实际输出的共享提交宽度和计数；本次没有重新编译或反汇编旧081e二进制，也没有声称两个源目录完整逐字节等价。当前gem5分支和实际运行配置直接核查。对单项差异的贡献仍需独立控制变量实验。

### 下一步可验证的假设

先用完全相同的页请求序列分别驱动两个MMU，逐项对齐提交带宽、FIFO/探测/合并/完成规则和PB阶段，再比较纯MMU时序；之后接回各自CPU，分开统计CPU拆分/重放。对入口队头阻塞、提交宽度和STLB命中完成路径分别做消融，每项新定义重新建自身baseline。最后再处理PA/DRAM对照及FS、显式PIM数据流。尚未执行这些消融，不能将35.57%的差值分配给具体因素。

本次完成的是配置与证据核查、对照算术和源码差异分析；没有验证1.552×具备跨模型/FS或真实硬件的可迁移性，也没有为获得正收益改变原实验定义。历史结果、失败与可比性边界保留。


MMU/Oracle对照及小型核查证据已同步至独立仓库`codex/gem5-bootstrap`，提交[0378035070fb](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/commit/0378035070fbd73539284268e8ed7add7850c478)，远端已独立核验；该记录是既有结果核查，尚未做因果消融。
