# 2026-10-28 · 从CPU推理和ISA语义明确权重布局

用户指出上一轮只解释了矩阵记号互换，没有充分回答体系结构与CPU LLM推理如何决定实际布局。本记录补充固定数学坐标后的明确结论、CPU源码证据与访问调度区别。旧记录保留；不是新的性能实验，也没有改变模拟器、ISA实现、数据布局或资源限额。

## 明确结论

统一用`W[输出,输入]`，`y[o]=sum_i W[o,i]*x[i]`描述权重。当前项目未量化BF16权重GEMV路径的输入维连续，因此在这一固定坐标下是行主序，允许行间padding；地址为`W0+o*S+2*i`，S为完整权重行的字节步长。

PIM沿用该指针和步长。代码中的`A[输入,输出]`及column-major是同一数据的转置数学视图，不能据此声称为了PIM重新转置了CPU权重。对外解释应先固定W的坐标，明确说“当前CPU权重是行主序W，PIM直接沿用”；需要对应旧代码字段时再说明A的列主序。

这只覆盖本项目检查过的BF16线性层权重路径。不能从PyTorch张量形状、C语言数组惯例或CPU支持AVX/AMX，就推断所有实际推理后端都采用同一种物理格式。KV、attention中间张量、量化块及其他后端分别审核。

## 体系结构分层

普通x86加载和页表/TLB没有通用的“这个对象是行主序矩阵”属性。加载指令定义地址、访问宽度和掩码等行为；地址生成逻辑与程序循环形成访问序列；页表/TLB负责线性页到物理页的映射、权限与属性。二维矩阵如何铺在一维虚拟地址空间里，是软件布局合同。

这不意味着ISA与布局无关。AVX连续向量访问适合连续元素；gather等指令又允许其它访问模式。AMX TILELOADD明确按基址、行数、每行字节数及行步长加载tile，矩阵指令会对元素对应关系作具体约定，但不会替应用程序自动辨认整个权重对象的数学方向。[Intel AMX官方示例](https://www.intel.com/content/www/us/en/developer/articles/code-sample/advanced-matrix-extensions-intrinsics-functions.html)展示逐行加载和stride；该例子是INT8教学例，不拿它证明BF16生产内核的完整打包规则。

新PIM同样必须明确指令内部地址公式。建议用固定W坐标描述现有语义：

```text
acc[o] += sum(i=0..31) BF16(tile_base + o*S + 2*i) * x[i]
o = 0..31
```

这是现有完整块语义的另一种写法，不是本次新增实现；S是原矩阵整行间距，不是默认64B。尾块、填充、权限和完整页面覆盖沿用已接受的后续设计要求。

虚拟地址连续不保证跨页物理连续；页内偏移保留。PA到DRAM的bank/row布局不会自动将CPU的行主序W重排成另一种虚拟布局，DRAM的row也不是矩阵的row。

## 为什么当前CPU decode采用这种布局

单序列、单token decode中的线性层可以用点积计算各输出。行主序W让同一个输出的所有输入权重连续，CPU可以顺序加载整行及输入向量，做向量点积，最后归约为一个输出。这便于充分使用连续缓存行、连续向量加载以及潜在的硬件预取；这些是访问模式的推理，不是本次测得的命中率。

本次SSH只读查看真机项目`/home/xfy/projects/xeon-llm-perf/local.json`中三个相关源码/库目录字段，没有导出完整配置。它指向：

- 源码：`/home/xfy/projects/pim-gemv-stack-stage512-20260927/llama.cpp-stage512`。
- 参考库：同根目录的`llama-build-v1/stage510`。
- 栈源码：同根目录的`stage513-source-v1`。

`ggml/src/ggml-cpu/ggml-cpu.c:1255-1257`在输出循环中将`src0_row+ir0*nb01`传入vec_dot，点积长度为ne00。`ggml/src/ggml-cpu/vec.cpp:139-158`的BF16内核要求nrc=1；AVX512BF16分支每轮沿输入维推进64元素，分别读取偏移i及i+32的两个512位向量，并调用dpbf16，最后归约累加器。也就是每个源数组每轮连续读取两段64B，返回一个输出点积。

当前ggml-cpu.c的SHA256为`463fc760031fa9081f537732ce758b18c831660b4daaf58141adf5bd795894dc`，与既有GEMV-only构建记录中的original_source_sha256相等；vec.cpp为`cda0babb53f9c8ff1faa7459b2c49019d15e5970dfe0c613d58e2659e919f524`。摘录和哈希保存于[CPU布局证据](../../reports/pim-weight-layout-20261028/cpu-decode-audit.json)。

已有7B ISA证据`standalone/xeon-llm-perf/reports/larger-models-2026-10-21/isa-evidence.json`记录在measured decode的ggml_vec_dot_bf16中实际单步执行vdpbf16ps；prefill执行tdpbf16ps。它来自此前相同二进制/输入的专门验证，不是本轮重新运行的动态证据。本次未重新编译或hash库和二进制，也未声称统计全部动态SIMD指令。已有报告明确这套真机路径未用oneDNN。

## 行主序并不是所有CPU推理的唯一解

固定W坐标后，列主序W可以按输入逐项广播x[i]，用连续的W[:,i]更新一组输出；通过输出分块和寄存器/缓存复用也可以高效。不能把“列主序+仍硬用逐行点积”导致的跨步访问，误当成所有列主序算法的必然后果。布局、循环次序和向量化方向需要配套比较。

prefill和多序列/批量decode中的线性层通常具有更大的矩阵乘法维度，常会分块、打包或交错数据以复用权重并适配SIMD/AMX。实际运行格式可能不是普通的完整矩阵行/列主序。[oneDNN Memory Formats规范](https://oneapi-spec.uxlfoundation.org/specifications/oneapi/v1.4-rev-1/elements/onednn/source/data_model/memory/formats)区分plain和opaque optimized格式，允许padding、blocking等；[MatMul文档](https://uxlfoundation.github.io/oneDNN/dev_guide_matmul.html)说明输入布局选择及any格式。引用这些仅说明后端可能选择不同布局，不能把oneDNN的行为移植成我们旧CPU实验的事实。

## 对地址翻译研究更重要的区别：相同布局，不同访问调度

源级简化示意：

```text
当前CPU BF16参考点积：
  对每个输出o：
    连续扫描W[o,全部输入]，得到这个输出

当前PIM原生循环（完整四槽组）：
  选定128个输出
  对每32个输入的一段：
    槽0计算输出0..31的这一段
    槽1计算输出32..63的这一段
    槽2计算输出64..95的这一段
    槽3计算输出96..127的这一段
```

PIM循环依据`reports/trace-method-audit-20261017/source/gemv.S`中的.Lrow、PIM_SLOT及四槽配置。它每条覆盖32个输出行上的各一段64B，四槽完整组可交替推进128个输出。这里不声称128个页会同时完成TLB查询；不同输出行也可能共享页。CPU程序顺序示意也不是承诺乱序硬件不会预取/重叠后续访存。

因此，矩阵布局相同，短时间活跃的页集合、映射复用距离、翻译并发和可合并请求仍可能不同。一条PIM包含多个页映射，也不意味着做完整个相同GEMV需要的新页总数按指令内段数倍增。完整遍历相同缓冲区时，两种算法覆盖的权重字节/页集合可以相同，但时间顺序不同；TLB miss、walk合并和关键路径开销不能只由布局标签推导。

PIM将更多计算折叠成较少退休指令，因此CPU与PIM的每千退休指令指标还存在分母差异。后续除各自MPKI外，应报告每token/每GEMV的翻译请求、不同页、独立walk与合并，以及同版baseline/Oracle周期。此处是方法论要求，没有新增或推算性能收益。

## 本次变更与后续

增加本说明、CPU小型源码证据及CHANGELOG索引。源文件哈希与既有构建元数据匹配；未新增性能样本、未改计算黑盒或完整页面实现、未恢复已停止的Stage536任务。上一轮完整页面原则保持；旧模型的覆盖方向认可不等于旧时序及28.36%结果获重新验收。后续应保持实际权重布局，先实现/核验完整页面覆盖，再做同版baseline和Oracle。

按项目规则仅提交本次三份文件，普通push，不修改独立xeon-llm-perf仓库或其它工作区改动。

同步过程：首次git ls-remote访问GitHub 443端口约21秒后连接失败，本地记录已保存；进行普通重试，最终同步状态以实际push及远端提交核验为准，不覆盖这条网络失败证据。

最终同步结果：本地分析提交79b93ee已保存；两次普通push均返回`curl 52 Empty reply from server`和sideband断连（第二次仅对该命令指定HTTP/1.1）。末次ls-remote确认远端仍为a82b839780eb544e1ba5acd67ddb67d779974e0b，没有收到本轮提交。因此为“本地已保存、GitHub未同步”；停止本轮重复重试，保留待后续普通push的提交，不force push。
