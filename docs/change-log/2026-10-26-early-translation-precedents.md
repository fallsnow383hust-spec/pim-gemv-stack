# 2026-10-26 · 提前翻译的设计历史与微架构依据

用户询问为何此前实验允许旧累加器未就绪时先翻译，以及现有处理器是否有先例。本次只读Git历史、项目文档和公开一手资料，未修改实验代码/配置、重新运行验收、启动对照或改变正在运行的Stage535任务。

## 已核实的本项目历史

本地Git提交`c603f45b74796279aae034b7f65b936d35c225ce`（2026-09-14，接入实际ChampSim OoO核心的Stage3）已经在`configs/stage3_translation_isolation.json`设置`early_translation=true`。同提交的`native/champsim_stage3/README.md`明确描述地址GPR就绪后可翻译、ZMM就绪后才执行，且列出`late_address`作为等待全部源就绪才翻译的对照。因此该机制早于矩阵单基址版本和本次49万合并的解释，不是看到该结果之后才引入的规则。

这是本项目自定义PIM前端扩展表达的设计选择，不能称为原生ChampSim或PIM ISA自动保证的能力。旧`core.patch`分别计算地址源与全部源就绪、经`prepare_pim_translations`调用后端；计算与架构完成仍保留依赖。早期v8配置还有地址live-in、固定计算和理想返回等明确简化，不能把其全部参数当作后来的完整原生trace实验。此次追溯只确认提前翻译这一规则的历史。

采用该设计的逻辑是：矩阵/向量地址来自GPR和循环步进，不依赖旧累加器数值；支持内部阶段分离的实现可以先处理地址，将旧累加器等待留给真正需要该值的阶段。现存记录证明这一设计被明确实现和作为对照变量，但没有找到当时逐项引用下列外部资料的记录；以下是本次补核的一手依据。

## 处理器先例

- [Intel Optimization Reference Manual，April 2012版](https://www.intel.com/content/dam/doc/manual/64-ia-32-architectures-optimization-manual.pdf#page=48)，§2.1.2.4在Sandy Bridge部分以`ADD RAX,[RBP+RSI]`为例说明取数和运算拆为两个内部微操作；§2.1.3说明调度器按每个微操作自身的源操作数就绪调度。由此可解释该形式的取数需要地址寄存器，最终加法才需要旧RAX。相邻内容也说明store-address/store-data分离。这里只引用具体代际/形式，不推广为所有x86指令的统一规则，也不把手册的端口数字当作当前Xeon参数。
- [BOOM LSU官方文档](https://docs.boom-core.org/en/latest/sections/load-store-unit.html#store-micro-ops)明确允许地址与待写数据分别就绪：先发出已就绪的一半，保留尚未就绪的一半。它直接说明同一架构指令不必等全部输入才能开始任何内部处理。
- [BOOM v4 LSU源码](https://github.com/riscv-boom/riscv-boom/blob/master/src/main/scala/v4/lsu/lsu.scala)的`can_fire_store_agen`／`will_fire_store_agen`路径使用DTLB，最终store执行入队则另要求地址有效、数据有效且地址不再是虚拟地址。这支持“提前地址处理包含翻译、最终写入仍等完整条件”的解释。来源为2026-10-26读取的master页面，不声称已综合、运行或校准该RTL。

这些先例支持拆分依赖的设计思路，不能证明本项目PIM具有商品硬件实现或精确相同的时序。新PIM指令仍须明确地址就绪检测、有限请求/翻译结果保存、TLB端口争用、故障与完成规则。普通CPU取数的先例也不意味着我们已经计入PIM数据流量和PTE共享DRAM争用。

## 实验解释与后续边界

提前翻译允许地址翻译等待与累加依赖等待重叠；因此Oracle测到的是在这种重叠已存在的基线上的额外收益。关闭提前翻译会改变基线结构，可能改变合并数和Oracle收益，方向与幅度需实际比较，不能按单项延迟相加推算或为了提高收益选择开关。

建议在论文明确声明此PIM前端能力，并以保持其余条件相同的early/late对照作为结构性敏感性检查；本次没有启动该检查，也没有改变已运行实验的定义。原结果及[上一条循环解释](2026-10-26-stage524-loop-translation-overlap.md)保留。源码身份采用上述完整Git提交和上一条已验证的Stage524源码哈希；未读取或重新hash大型trace/模型。本次无新的实验失败或修复，仅补充依据和论证范围。
