# 分阶段实验与验收门槛

实验按阶段递进。每阶段报告包含源码指纹、实际运行机器、测试日志、case结果和尚未建模的部分。
只有通过当前阶段的验收，才把其输出用于下一阶段；报告不会把待实现模块写成已实现。

| 阶段 | 实现内容 | 正确性验收 | 状态 |
|---|---|---|---|
| 1 | column-major lowering；逻辑acc映射双ZMM；v8 trace；PC、依赖、VA/page解释 | 随机数值、逐元素oracle、R不变性、尾块、FP32跨tile保留、两源转换顺序、损坏trace拒绝、闭式page fanout | 已实现；运行结果见stage1报告 |
| 2 | 固定ChampSim版本；独立L1 DTLB/STLB/PTW/PSC/MSHR及prefetch buffer；实际clock适配器 | 单请求解析时延、相联冲突、4/3/2层walk、并发上限、同页合并、demand/prefetch仲裁、资源泄漏检查 | 服务器验收通过；32项C++测试×2构建、24组trace/344,400次翻译；尚未接入O3_CPU |
| 3 | 实际O3_CPU接入；一条PIM/双ZMM/多地址翻译/固定计算黑盒 | 单ROB契约、精确RAW、地址提前准备、故障不发射、串行/流水化II、独立等待与反事实对照 | 原语义测试通过；旧跨指令轮转时序数字已废止，不是完整LLM/cache/DRAM模型 |
| 3.5 | PTE物理请求进入ChampSim L1D/L2/LLC/DRAM；CPU结果数据共享相同资源 | PTE/响应守恒、64B PTE行驻留但不旁路TLB、固定延迟旋钮隔离、数据执行门控、PA oracle、逐PIM指令连续地址注入、双构建与确定性 | 旧轮转结果已废止；修正后的服务器重跑结果见stage35-multi-address-server |
| 4 | demand-only、next-page、PC-stride与adjacent-PTE比较 | 禁止未来trace泄漏；已知同指令VPN不算预测；无预取退化一致性；逐ticket accuracy/timeliness及walk减少量；共享资源公平性 | 旧轮转结果已废止；修正后的服务器重跑结果见stage4-multi-address-server |
| 5 | CPU+PIM marker trace、真实LLM干扰、翻译瓶颈与硬件敏感性 | marker过滤与trace顺序；CPU/PIM分源DTLB/STLB；PTW queue/walker；PTE cache/DRAM；PIM最慢子地址；固定workload反事实 | 5.1–5.3严格1C1T服务器验收通过；多线程、多核与翻译预取仍是后续阶段 |

阶段2补全的建模选择包括：TLB每周期查找带宽与候选set组织，L1/STLB MSHR如何占用，
PTW访问页表内存的时序与缓存路径，PB探测次序，demand/prefetch公平仲裁，4KB/2MB/1GB共存时索引与替换。
原JSON配置不足以自行推出这些选择。v2配置和native/mmu/README.md明确记录新增假设；它们不是Xeon实测值。

PIM的L、II、engine数与队列深度不能混为一项：translation queue、ready command queue和
in-flight execution capacity分别限制。每条PIM已翻译的PA必须保留到发射，不能要求TLB仍保有所有条目。
端到端收益用相同模型、相同初始状态的demand-only对照；理想计算配置仅是隔离实验，
未经证明不能宣称它在所有硬件配置下给出严格数学上界。

地址序列本身由lowering确定；TLB miss、prefetch timeliness和accuracy也可能受调度/资源竞争影响，
不能把后者都视为与PIM并行度无关。wall-clock stall归因采用明确的互斥规则并补充counterfactual，
不能把各指令重叠的等待相加当作整个程序停顿。

源码遗留的Python simulator是单级全相联TLB+固定walk模型，无限pending walks等简化尚未消除；
PIMWindowPrefetcher读取未来记录，只能标记oracle。它们不作为最终论文时序数据来源。

阶段1报告可本地与服务器分别保留。Word旧文档不是v8规范；当前以README、v8 manifest和阶段报告为准。
