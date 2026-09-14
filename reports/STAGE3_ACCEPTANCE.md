# 第三阶段验收：PIM 已进入真正的 OoO 核心

本阶段已在你的 Xeon 6 服务器完成并通过验证。
与第二阶段的区别是：现在真正运行 ChampSim 的 O3_CPU、寄存器重命名、ROB执行/完成/提交路径，
不再只是独立MMU加时钟适配器。使用专用v8 trace入口和translation-isolation数据路径，
并不是已经完成完整LLM/CPU缓存/DRAM模拟。

## 1. 现在一条PIM指令会经历什么

1. 进入核心，占一个ROB项；不会拆成32条架构load。
2. 两个ZMM源绑定到各自的真实producer，两个目的分配新的物理寄存器版本。
3. 地址GPR就绪后，内部根据matrix/vector基地址、stride和valid配置派生访存。
4. 逐个取得PA，保存在该指令上；即使之后TLB淘汰了这些条目，也不必重译。
5. 全部翻译完成、ZMM输入就绪、满足保守内存排序且执行资源可用后，才能开始PIM计算。
6. 固定计算延迟结束后，在同一次核心完成动作中把两个目的ZMM标为有效；随后按ROB顺序提交。

满tile有32个矩阵列片段，**另加1个输入向量片段**；因此是33个地址范围，而不是33条指令。
跨4KB边界时还会拆分范围；K尾块不访问无效列。M尾块依照已确定契约读取填充后的64B。
输出仍然先落在现有ZMM寄存器中，最后由CPU转换并存储BF16结果。没有新加PACC架构寄存器。

## 2. 用一次真实运行说明“乱序但不乱提交”

下面来自 `M=37, K=65, R=4, 4KB, beta=1` 的baseline。有效输出只有3块，
所以使用3对ZMM。时间单位是**模型周期**；不是服务器实际执行PIM的硬件周期。

| 动态id | PC | 有效矩阵区域 A[M,K] | 累加寄存器 | 翻译全完成 | 数据就绪 | 开始计算 | 完成 | 提交 |
|---:|---|---|---|---:|---:|---:|---:|---:|
| 13 | 0x401000 | M[0:32], K[0:32] | zmm0:zmm1 | 331 | 224 | 332 | 364 | 365 |
| 14 | 0x401008 | M[0:32], K[32:64] | zmm2:zmm3 | 332 | 224 | 333 | 365 | 366 |
| 15 | 0x401010 | M[0:32], K[64:65] | zmm4:zmm5 | 283 | 226 | 284 | 316 | 366 |
| 16 | 0x401000 | M[32:37], K[0:32] | zmm0:zmm1 | 333 | 364 | 365 | 397 | 398 |
| 17 | 0x401008 | M[32:37], K[32:64] | zmm2:zmm3 | 334 | 365 | 366 | 398 | 399 |
| 18 | 0x401010 | M[32:37], K[64:65] | zmm4:zmm5 | 283 | 316 | 317 | 349 | 399 |

区间采用左闭右开；这里列的是有效逻辑区域，不隐瞒尾块填充读取。
前三条使用x[0:32]；后三条使用x[32:37]及填充。相同PC重用相同输出寄存器槽，
不同动态实例沿M推进；换PC对应不同K输出块。这并不是“一个PC固定绑定整个矩阵的一列”。

这张表可以直接读出三件事：

- **不同输出块可以重叠。** id13计算尚未完成，id14已经在计算。
- **同一输出块必须守RAW。** id16在333周期就拿齐PA，但要等id13在364周期完成后才能继续累加。
  它的两个ZMM源的真实producer都是id13，而不是仅按PC猜依赖。
- **乱序执行仍然顺序提交。** id15只有一个有效输出列，翻译较早完成，284周期就开始计算，
  比id13早；但必须等前面的指令提交后，才能在366周期提交。

对应服务器文件：
`/home/xfy/projects/pim-gemv-stack/artifacts/stage3-server/m37_k65_r4_4k.baseline.audit.json`。
其中还保留每个VA/PA和各次翻译的提交、完成时刻。

## 3. 验收结果

| 验收项 | 结果 |
|---|---|
| 真正O3_CPU微测试 | 16项，Release和ASan+UBSan两种构建均通过 |
| 不同trace | 24组：3个shape × 4种页策略 × R=1/4 |
| 对照运行 | 每条trace四种配置，共96次 |
| 架构指令审计 | 51,424条，PC、源版本、完成/提交和指令数量全部通过 |
| 翻译审计 | 1,377,600次，VA、PA、page size、请求/响应守恒和执行门控全部通过 |
| 解释信息隔离 | 故意破坏mb/kb、footprint、注释依赖等字段，原生模拟结果完全不变 |
| 旧阶段回归 | 第二阶段MMU/clock测试通过；Python 26项测试通过 |
| 重复性 | 完整验收跑两轮，96组时序汇总与语义审计结果逐组一致；选定audit在Release和sanitizer下完全相同 |

shape为 `(37,65)`、`(4096,64)`、`(8193,129)`；包含4KB、2MB、1GB和真正的混合页访问。
这些是**正确性验收shape**，不是代表完整LLM层形状分布的最终benchmark套件。

测试还专门检查：两半ZMM来自不同producer、地址GPR依赖、WAR/WAW重命名、有限ROB/寄存器资源，
单条在途和多个engine的区别、队列满时等待、TLB淘汰后PA保留、故障不执行/不提交。

同时修正了原核心一个调度问题：已重命名后的物理寄存器号不应再作为架构RAT下标。
3,000条指令回归覆盖了物理号大于255和寄存器循环回收，ASan/UBSan通过。
这个改动只在第三阶段隔离工作区，旧GEMM/STAR工作区和阶段二分支保留。

## 4. 四种对照到底在回答什么

| 模式 | 相对baseline只改变什么 | 回答的问题 |
|---|---|---|
| baseline | 不变 | 有限MMU下，允许地址先于累加数据准备的时序 |
| late_address | early_translation=false | 如果必须等ZMM数据后才发翻译，会多等多少 |
| serial_engine | PIM在途容量64→1 | 硬件只能同时处理一条PIM时有什么影响 |
| ideal_translation | 翻译采用显式零延迟oracle | 保留地址发送/队列/计算成本后，去掉翻译等待会如何 |

四种模式的指令、地址、源producer签名必须相同；不是通过更换workload制造差异。
ideal_translation不是预取器，也不宣称对任意资源模型都构成严格数学上界。

举两个结果（其余见服务器报告）：

| case | baseline | late_address | serial_engine | ideal_translation |
|---|---:|---:|---:|---:|
| M=37,K=65,R=1,4KB | 547 | 775 | 547 | 364 |
| M=37,K=65,R=4,4KB | 407 | 469 | 486 | 224 |
| M=8193,K=129,R=4,4KB | 46,384 | 92,744 | 69,846 | 42,523 |

R=1时baseline和serial相同是合理的：只有一个累加链，本来就不能并行计算不同输出块。
R=4时才存在可被硬件利用的独立链，限制在途容量就会改变周期。

还要注意：baseline自身已经允许普通OoO地址提前准备，因此不能把late_address的全部损失
包装成“我们预取器的收益”。同样，ideal_translation仍保留每周期1个地址的发送带宽；
剩余周期可能来自地址吞吐、RAW和计算，而不是翻译miss。后续实验需要审计这些假设，
并用真实LLM shape/干扰负载验证，不能从这组验收结果直接宣布论文收益。

## 5. 本阶段明确没有做什么

当前PIM黑盒为L=32、II=1、engine=1、在途容量64；translation/ready队列分别32项。
它们都是配置假设，不是AiM或Xeon实测参数。128B结果返回不收取额外字节带宽代价，
但正常核心每周期完成/提交指令的带宽仍然有限。

CPU load/store也经过同一个有限MMU；但其数据服务延迟固定，不经过stock数据cache/DRAM。
GPR地址生成、循环分支、mask setup及其他LLM kernel仍未加入。原生目标使用v8 reader，
不是把新指令硬塞进stock trace格式。没有OS缺页处理/重启或wrong-path PIM恢复。

因此这里的cycles/IPC是**冷启动有限compute slice的模型指标**，不是完整GEMV/LLM时延。
全局周期归因使用互斥bucket；逐指令重叠等待另行统计，不直接累加成CPU stall。

本阶段没有实现或比较预取算法。第四阶段才以这个已验收的核心为基础接入策略。

## 6. 文件、版本与复现

- [服务器详细报告](stage3-server/REPORT.md)
- [逐case、每PC贡献和源码指纹](stage3-server/results.json)
- [Release微测试](stage3-server/native_tests_release.log)
- [ASan/UBSan微测试](stage3-server/native_tests_sanitizers.log)
- [核心接入契约与所有假设](../native/champsim_stage3/README.md)
- [配置文件](../configs/stage3_translation_isolation.json)

软件栈受测提交：`127a39c`。源码内容SHA256：
`bc60db1d372a07118a721b58beb2399933a27899434ee56047d1023f2e6b4de2`。
ChampSim受测提交：`7ad6e29e32fe174309d299fc57dd93d504350fcd`。
报告生成后只有验收说明/日志提交，不改变受测源码内容。

```bash
cd /home/xfy/projects/pim-gemv-stack
source .venv/bin/activate
bash scripts/run_stage3.sh /home/xfy/projects/ChampSim-pim-stage3 \
  /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux
```

软件栈分支 `codex/stage3-ooo`；ChampSim分支 `codex/pim-ooo-stage3`。
大体积trace/audit留在服务器 `artifacts/stage3-server/`，不上传Git；脚本可重生成。
