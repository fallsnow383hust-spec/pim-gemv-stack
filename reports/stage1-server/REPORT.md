# 第1阶段：ZMM ISA 与地址 trace 正确性报告

状态：**passed**。本报告由代码运行自动生成。

运行时间（UTC）：2026-09-13T06:00:35.607065+00:00。环境：Linux-7.0.0-22-generic-x86_64-with-glibc2.43；Python 3.14.4；NumPy 2.5.2。

单元测试：20 项；失败 0；错误 0。
实验验收：60 个 case，其中 48 个进行了数值校验，其余只检查地址。

## 本阶段实现

- 每个逻辑累加块映射到两个512-bit ZMM；一条 PIM 指令读写这两个寄存器。
- R=1/2/4/8 对应2/4/8/16个累加 ZMM；zmm30用作最终转换临时寄存器。
- 初始化、beta=1的BF16扩展、FP32→BF16转换和最终存储均展开为独立事件。
- 每个源 ZMM 都记录 RAW 生产者；一个 PIM 事件仍只有一个退休单位。
- 固定 column-major、M方向分块归约、K方向有限寄存器 blocking。
- matrix/vector 地址从基址和stride重新派生，与独立存储布局产生的ground truth逐项对照。

## 通过的正确性证据

随机BF16输入下，双ZMM执行器与原逻辑累加模型比较最终输出bit；不同R的结果必须一致。另用整数数据逐元素求和验证索引与输出顺序，避免只用相同BLAS路径自证。
专门测试累加1、1/256、1/256，确保得到1+1/128，能发现逐tile误转换BF16。篡改地址、RAW生产者、转换源顺序和事件顺序都必须被validator拒绝。

Intel转换顺序：VCVTNE2PS2BF16 dst, high, low；第二个源进入结果低半部。测试覆盖NaN、Infinity和FP32 denormal转signed zero。PIM内点积树及特殊值传播尚未定义为真实AiM行为。

## 地址证据（无时序）

| M×K | 页面策略 | PIM条数 | 每条PIM的unique pages分布（含vector） |
|---|---|---:|---|
| 4096×64 | 4k | 256 | {'33': 256} |
| 4096×64 | 2m | 256 | {'2': 256} |
| 4096×64 | 1g | 256 | {'2': 256} |
| 4096×64 | mixed | 256 | {'33': 256} |
| 11008×64 | 4k | 688 | {'33': 688} |
| 11008×64 | 2m | 688 | {'2': 688} |
| 11008×64 | 1g | 688 | {'2': 688} |
| 11008×64 | mixed | 688 | {'33': 688} |
| 4103×33 | 4k | 258 | {'2': 129, '33': 129} |
| 4103×33 | 2m | 258 | {'2': 258} |
| 4103×33 | 1g | 258 | {'2': 258} |
| 4103×33 | mixed | 258 | {'2': 129, '33': 129} |

M=4096时LDM×2=8192B：4KB下32列各落在不同页，再加vector共33页。
矩阵仅512KiB，2MB/1GB策略把矩阵放在一个大页，vector在独立页，因此是2页；mixed只对完整大页覆盖区间使用大页，此例仍用4KB。
这些页面是可控replay映射，未申请服务器操作系统huge pages，也未测实际TLB。

## 现阶段不能声称的结果

本阶段没有CPU OoO/MMU时序、没有预取收益或LLM speedup。1个rob_entries字段是下一阶段的模型契约，尚未由ROB模拟器验证。
trace是算子计算片段：GPR地址运算、loop branch、mask/config setup为外部输入，不能直接当完整CPU trace计算IPC。
ZMM替代累加架构状态，但若保留新持久TILECFG仍需定义上下文保存；旧累加值如何到PIM或在哪里执行跨tile加法，以及权重PA placement，都留给硬件接入阶段明确。

## 阶段门槛与后续

阶段2：固定ChampSim版本；实现并测试独立MMU时序（hit latency、walk层数、MSHR、PTW、PSC、prefetch buffer及资源仲裁）。
阶段3：一条PIM+两个ZMM依赖+批量翻译+固定执行黑盒；验证translation与累加依赖解耦、无重复stall归因。
阶段4：demand/next-page/stride/adjacent-PTE和PIM-aware对比，之后才考虑Pythia移植。
阶段5：Pin/marker完整CPU+PIM trace与PIM latency/II敏感性。每阶段均须有通过的测试和独立报告。

复现命令：`python -m pimstack experiment --stage 1 --output reports/stage1 --artifacts artifacts/stage1`。
验证已有trace：`python -m pimstack validate --trace <file.jsonl>`。

源码指纹：`1111ba8437582d6b60b15dfd861eca3379f518e335c562a463ac01d41e0c34cf`。详细数值见同目录results.json，测试日志见tests.log。

参考：[Intel VCVTNE2PS2BF16指令语义](https://cdrdv2-public.intel.com/671110/325383-sdm-vol-2abcd.pdf)。
