# 2026-10-20 · 原生 GEMV 单独测量与 TLB 指标澄清

用户要求解释为何分读/写 STLB-miss、MPKI 为什么小于1、当前GEMV实现路线，
并询问能否只测GEMV。本次改动限于独立
[xeon-llm-perf 仓库](https://github.com/fallsnow383hust-spec/xeon-llm-perf)，
PIM主仓库仅增加交接日志和索引。没有修改模拟器、Oracle、地址布局或Stage533配置。

## 修改、版本和输入

原来只统计整段decode，新增真实ggml权重MUL_MAT入口/出口的perf_event_open计数，
包含输入格式转换、点积、输出和路由记账，模型内其他算子仍执行但不累计。
单独保存逐层/逐矩阵的原始计数，并增加同次读写STLB miss联合组，
用共同instructions分母计算合计MPKI。没有把不同运行中位数简单相加。

CPU路线保持BF16权重、F32输入转换成BF16、AVX-512 BF16点积、FP32累加/输出；
AMX用于prefill，未引入oneDNN，历史pim_bf16_gemv只是路由名。
原C调度对象沿用原编译参数添加两个hook，其余固定库不变。
新插桩二进制SHA256为
`6a4f28c504a5abdcd9369f4dfce00a6cc03d1cb66488951769116a8a6c99766a`。

基线native提交`e9dd0ab44262188a6801a4aa786897cb13c3ad24`，
llama.cpp为`930e2fa5995789efbf249a8bf61325bb626e417b`。
本轮代码、原始计数、报告和日志已普通推送至独立仓库main，
提交`6a51f32a59ec17195fccffe53fa29bb6c71197dd`。
服务器main也已快进到同一提交并现场确认工作区干净；同步前227个本轮文件先逐项核对、
备份到忽略的runs目录，原始测量和失败目录均保留。
实际执行脚本快照及原始源码/对象/库哈希保存于报告目录；采集后仅修复构建脚本
对已提交vendor目录的复用检查，不更改运行和计数代码，也未重跑采集。

复用DeepSeek1.5B、SmolLM2-135M、Qwen2.5-0.5B、SmolLM2-1.7B现有BF16模型与输入，
未下载、复制或重新hash大权重/trace。55prompt、8预热+8测量token、CPU2单线程、
F32 KV、context256。不同词表/历史输入不构成严格相同语义前缀的跨模型配对。

## 验收、失败和正式短窗口采集

首次链接wrap没有截获同C文件内调用，因缺少gemv.json被拒绝；
失败构建与目录保留，未混入通过数据。改为真实C函数hook后，
四模型各3对原程序/插桩对照共24次通过，预测、窗口、调用数一致。
整段decode中位时间增加约0.8%–3.0%；每次保留64次空边界校准，未扣除原始计数。
Linux16项测试通过，Windows15项通过、1项Linux管道协议测试跳过。

本轮正式原生采集四模型×8事件组×3重复共96次全部通过，running=100%。
每个静态GEMV算子在8token窗口均有8次调用；完整JSON和CSV共192份，
本地逐字段对照并独立重算汇总一致。原始运行日志仍保留在服务器忽略的runs目录。

| 模型 | GEMV ms/token | 占插桩后decode时间 | 同次读写STLB-miss合计MPKI |
|---|---:|---:|---:|
| DeepSeek 1.5B | 190.634 | 98.507% | 0.015537 |
| SmolLM2-135M | 17.940 | 91.454% | 0.037503 |
| Qwen2.5-0.5B | 60.269 | 97.318% | 0.038218 |
| SmolLM2-1.7B | 206.353 | 96.247% | 0.013798 |

需求读walker活跃周期约0.0675%–0.1227%；只圈GEMV后MPKI仍低，
不能只用整段decode“稀释分母”解释。MPKI是每千退休指令的事件数，不是缺失百分比，
STLB miss也不包含由STLB接住的一级TLB miss。
没有证据将全部低计数归因于预热、大页或硬件预取。

本次整段插桩decode每次观察7或9个minor fault、0 major fault，
与算子记录表首次使用相符但未按fault地址逐次确认；不能沿用旧零缺页描述。
空边界周期小不保证稀少TLB事件零扰动；在途walker事件也可能跨算子边界。
这些限制保留在报告中，没有因此删样本或改变负载定义。

## 比较边界、资源和查询

旧整段decode数据仍按原范围解释；新表不能与旧表混算加速比，
不能拿不同运行相减精确归因某个算子。walker活跃比例不等于CPU停顿或可消除开销。
本轮不支持宣称这些Xeon负载存在高需求页遍历停顿；PIM翻译贡献仍需受控模拟对照。

守卫仍为64GiB磁盘/32GiB内存预留、12GiB进程地址空间、180秒超时、
256MiB代码日志目录。96次进程耗时合计约329.083秒，GEMV窗口91.293秒。
导出时现场无本轮decode进程，磁盘约73.36GiB空闲，原生目录归档前约85.4MiB。
未改系统设置、清缓存或提高资源上限；Stage533正式模拟实验没有启动。

本地：
`standalone/xeon-llm-perf/reports/gemv-only-2026-10-20/REPORT.md`。
GitHub：
[报告和逐算子数据](https://github.com/fallsnow383hust-spec/xeon-llm-perf/tree/6a51f32a59ec17195fccffe53fa29bb6c71197dd/reports/gemv-only-2026-10-20)；
[独立仓库修改日志](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/6a51f32a59ec17195fccffe53fa29bb6c71197dd/docs/change-log/2026-10-20-gemv-only.md)。
待办是进一步解释低计数的硬件成因及开展有独立控制变量的性能收益实验，
不能将本次计数直接变成论文加速比。
