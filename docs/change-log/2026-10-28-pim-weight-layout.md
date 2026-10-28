# 2026-10-28 · 完整页面翻译原则与权重矩阵布局

用户目标：已选择以一条PIM的完整访问范围所涉及页面为基础建模，允许同页映射复用和进行中的walk合并，计算仍可为黑盒；进一步确认权重在ISA接口中的行/列主序。

本次完成设计口径记录、服务器既有源码只读核查和两个算术核验。没有修改模拟器、配置、trace、页表布局或Oracle，没有启动正式/小样本性能实验；完整页面模型尚未在本轮实现或验收。当前运行实现仍是冻结Stage534的matrix_base_vector。后续实现不能将这份设计记录当作代码已切换的证明。

## 已接受的翻译原则及历史结论边界

对普通进程虚拟地址，覆盖所有实际访问字节对应的映射和访问权限。相同页的映射可以复用；未完成的同页walk可以合并等待。范围数、不同页数、实际TLB请求数、未命中数、独立walk数分别记录，不能混称“需要翻译几次”。页身份须包含地址空间上下文；当前工作负载为单应用线程。

早期expanded模型展开完整访问范围的方向与该原则一致。这不等于已经验证旧模型的端口、请求拆分、同页去重、时序和计数实现，也不能直接恢复其28.36%旧收益。更不能把“32段矩阵+1段向量”直接记为33次walk。新模型须用同版后端、同trace、同布局和同ROI重新建立baseline/Oracle。

Stage535的1.5666%及Stage536 1.7B的0.3799%仍属于各自matrix_base_vector实验；保留历史结果，不将其作为完整页面模型收益。只改变矩阵的数学记号不改变地址或已有结果；真正改变布局、访问范围或翻译时序则必须另立对照。

## 实际布局：同一份字节的两种矩阵记号

沿用现有接口命名：M是输入/归约长度，K是输出数。每个权重是2B BF16，LDM是相邻完整输出权重向量之间的元素步长，LDM≥M。

| 记号 | 逻辑形状 | 行/列含义 | 存储描述 | 运算 |
|---|---|---|---|---|
| 神经网络常用W | K×M | 行=输出，列=输入 | 行主序，每一输出对应的输入权重连续 | y=W x |
| 当前PIM接口A | M×K | 行=输入，列=输出 | 列主序，每一输出对应的输入权重连续 | y=Aᵀ x |

两者满足A[i,j]=W[j,i]，对应地址完全相同：

```text
VA(A[i,j]) = A0 + 2*(j*LDM+i)
VA(W[j,i]) = W0 + 2*(j*LDM+i)，W0=A0
```

这里的转置是数学视图，不要求搬动字节。例如W的两行为[a,b,c]、[d,e,f]；A的三行为[a,d]、[b,e]、[c,f]。W按行、A按列展开，均为[a,b,c,d,e,f]。此3输入/2输出例子仅解释存储记号，不是满足原生32元素块要求的可执行PIM用例。Python已核验两种展开及全部元素地址相等。

[PyTorch Linear官方文档](https://docs.pytorch.org/docs/main/generated/torch.nn.Linear.html)定义权重形状为[out_features,in_features]，用于说明常用轴记号。项目的实际存储结论来自下面核对的PIM调用、原生汇编和trace元数据，不由PyTorch文档推断。

通用x86地址翻译机制不识别“矩阵行/列”，它处理地址和页属性；自定义PIM的操作语义负责定义输入轴、输出轴及步长。当前接口固定为上述A的列主序。PA到DRAM的bank/row解码发生在翻译之后，不会自动更改程序可见的虚拟布局。

## 调用链核查：PIM入口没有额外转置权重

服务器根目录为`/home/xfy/projects/pim-gemv-stack-stage512-20260927`。Stage536已保存manifest指向stage513-build-v1的采集程序及stage513-source-v1的采集源码。本次直接读取该构建checkout和对应小型源码，checkout HEAD为`930e2fa5995789efbf249a8bf61325bb626e417b`，与构建脚本固定版本一致。

- 实际`stage513-build-v1/llama.cpp-stage512-clean/ggml/src/ggml-cpu/ggml-cpu.c:1474-1484`：`PimNativeArgs`的矩阵直接取`src0->data`，M/K取`ne00/ne01`，LDM取`nb01/sizeof(ggml_bf16_t)`；要求`nb00==2`。这里没有分配或填充另一份转置/分块权重。输入向量可能来自此前F32→BF16转换的`params->wdata`，不能把这个向量转换误认成矩阵转置。
- 对应`stage513-source-v1/integrations/llama_cpp/stage512/llama-stage513-clean.patch:28-38`给出同样调用；`stage513/CMakeLists.txt`启用该采集分支。
- `integrations/pim_native/pim_native.h:10-22`明确普通BF16列主序、不是packed tile；`gemv.S:53-60`把LDM乘2放入R10，作为真实列间距。
- 本地`reports/trace-method-audit-20261017/source/native_pim_trace.py:255-268`要求矩阵tile基址为`matrix_va+(kb*32*ldm+mb*32)*2`，向量tile基址为`vector_va+mb*64`，R10为`2*ldm`。
- Stage536 1.7B保存的`model/capture/workload.json`明确`pim_matrix_layout=column-major`，1+1窗口、四对累加器。它是已保存的采集元数据，不是本轮新运行。

本次只证明PIM调用边界没有额外权重转置/打包；没有重新审核所有GGUF转换器的上游数值重排、量化格式或其他CPU/GPU后端。原生PIM marker仍靠既有DBI功能模拟，不代表Xeon拥有这条PIM硬件指令。

## 对单条32×32访问范围的直接含义

从完整A中取输入起点i0、输出起点j0：

```text
tile_base = A0 + 2*(j0*LDM+i0)
第j个输出的权重段 = [tile_base+j*(2*LDM), tile_base+j*(2*LDM)+63]
j = 0,...,31
向量段 = [X0+2*i0, X0+2*i0+63]
```

32段各自包含32个连续BF16输入权重。相邻段间隔是完整矩阵的`2*LDM`，不是固定64B；只有LDM=32或显式tile打包布局才是相应的紧密2KiB矩阵块。当前没有这种tile重排。

算术例子：LDM=4096、矩阵tile基址0、向量基址0x8000000、4KiB页，均按64B对齐。32段分别从0、8192、16384等地址开始，矩阵有效载荷2048B，但首末范围跨度254016B；矩阵覆盖32个不同页，另加向量1页。枚举核验为33个不同页。这是几何例子，不是对实际trace做出的页数分布统计，更不等于33次walk。

同一输出块下一归约轮基址增加64B时，只要对应片段没有跨页，上一轮32段所需的页映射都可能被继续复用。基址每轮增加64B与一条指令横跨很多页可以同时成立。

如果固定A的轴定义不变，真的把A[M,K]改成行主序，则同一输出列将变为跨行收集，这是另一种地址布局。Stage534仍保留这种可选row-major扩展，不能把它与“同一份列主序A换写成行主序W”混同；旧逐元素展开也不能被解释为架构强制的1024次独立页翻译。当前LLM实验选用的是column-major。

## 证据、验证与后续实现要求

小型源码摘录、来源路径、SHA256、旧workload元数据摘要以及两个算术核验保存在[静态核查证据](../../reports/pim-weight-layout-20261028/source-audit.json)。没有扫描、复制或重新hash任何GGUF、大trace或二进制，没有核查/操作运行进程。

| 小型源码 | SHA256 |
|---|---|
| 实际构建checkout的ggml-cpu.c | 87363fed798ea299905e0b5bd15848b9b04aa1154f98f055397c1db43de29e10 |
| llama-stage513-clean.patch | 29464660b9fc16992f9522936aa4b93bd39ed98355f59dc4fc7412a513b303ff |
| pim_native.h（服务器和本地副本一致） | ed7054c23d8627273d675408f9bf2bd3627fef1e52bec39805b48d902aafb8ce |
| gemv.S（服务器和本地副本一致） | e324dfe37356d975601e3e5d33e991dc5452ebb2f8fd2b30e22467cde6299fb4 |

后续实现沿用当前权重布局，以完整访问范围导出需覆盖的页，明确同指令同页复用、跨指令映射复用、在途walk合并及有限翻译资源。保持既有计算黑盒的资源/延迟约定，避免将布局、计算和翻译同时变化导致归因不清。完整/尾块、跨页和地址空间标识须遵循明确合同；现有valid_m尾部的填充读取语义不能被静默改变。先验证覆盖和统计，再建立同版本baseline与Oracle。

本次没有性能验收失败或修复。变更仅为本日志、CHANGELOG索引及小型只读证据；普通commit/push同步，保留全部历史结论及失败证据，不提交工作区其它变更。
