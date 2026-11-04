# 32B 性能重放的统计清单

用户要求参考侧边窗口的实验，尽量一次重放把能同时观察的数据收齐。已对照正在进行的“完整第 5 层 TLB 分组冲突与遍历时序”方案，以及 1.7B/7B 的 MSHR、逐指令拖尾、驱逐再访、配对大页和预取实验。这里只读取其小型方案/源码/结果，没有操作另一实验的运行进程、输入或配置。

当前完成统计配置和离线导出，**32B 性能重放尚未启动**。机器可读清单见 [contract.json](../../experiments/qwen32b-replay-metrics/contract.json)：27 组要求，包括 18 组现成输出、8 组待统一接入/验证的被动观察、1 组独立配对收益。“一次”指同一配置一次运行同时收齐观察项；基线无法同时产生 Oracle 或优化后的周期。

## 指标覆盖

| 统计/验收组 | 内容及口径 | 当前状态 |
|---|---|---|
| 工作量与吞吐 | 同一测量窗的 CPU+架构 PIM 指令；输入并集计数不是测量窗分母。 | 已有时序输出；可完整导出 |
| 整机周期分解 | 互斥分解和等于总周期；translation 项不是干预得到的净减速。 | 已有时序输出；可完整导出 |
| 翻译请求归属 | 保留 CPU、PIM matrix/vector/other、prefetch 的互斥 owner，非互斥 consumer 另列。 | 已有时序输出；可完整导出 |
| L1/STLB 命中、未命中与 MPKI | tag 与 effective 分开；每千 CPU+PIM 与每千 PIM 两种分母明确标名。 | 已有时序输出；可完整导出 |
| 独立遍历与合并请求 | STLB miss、walk-path 响应、merged waiter 与独立 walker 不能互换。 | 已有时序输出；可完整导出 |
| PTW 准入、排队和服务时间 | 原样保留 count/sum/avg/p50/p95/max；不把服务时间总和当净停顿。 | 已有时序输出；可完整导出 |
| MSHR/队列/walker 饱和 | 阻塞周期可重叠，不能相加为整体周期；峰值以实际输出的时间范围为准。 | 已有时序输出；可完整导出 |
| 页表遍历缓存 | 逐层查询/命中/未命中、deepest hit、跳过层数，分 origin 与 demand consumer。 | 已有时序输出；可完整导出 |
| PTE 层级、合并与服务 | PTE references 与物理 transactions 分开；L1D/L2/LLC/DRAM 分布及共享 cohort 不重复相加。 | 已有时序输出；可完整导出 |
| 最慢子地址 | 翻译总跨度、最慢页提交等待/服务、最后与倒数第二页间隔、路径计数与分布。 | 已有时序输出；可完整导出 |
| PIM 指令各阶段时间 | 地址就绪到完成、翻译完成到 issue/complete，保存全部原始分布。 | 已有时序输出；可完整导出 |
| 翻译与 RAW 重叠 | translation_only、translation_and_RAW、等待数据和地址未就绪分别报告；是 entry-cycle 而非全局互斥周期。 | 已有时序输出；可完整导出 |
| 请求阶段和拥塞根因 | 保留阶段占用、拥塞期间占用、按 origin/path 分组的直方图；所有原始子字段完整导出。 | 已有时序输出；可完整导出 |
| PIM 计算、队列、返回与 CPU 合并 | 按 group/lane 统计服务、排队、返回字节与合并；父等待及其子项不可重复相加。 | 已有时序输出；可完整导出 |
| CPU 数据缓存和 DRAM | 数据/PTE 分离、缓存 hit/miss/merge、DRAM row hit/miss、延迟；PIM 数据/PTE 竞争等未建模项不虚构。 | 已有时序输出；可完整导出 |
| 预取行为与代价 | 策略开启时记录候选、发出、拒绝、及时/迟到/驱逐/驻留、lead/queue 等；基线策略 none 不代表测过预取收益。 | 已有时序输出；可完整导出 |
| 地址、布局和硬件口径 | 保存地址展开模式、布局摘要、页表层级、容量、二进制/config/输入版本；没有配对身份不算加速比。 | 已有时序输出；可完整导出 |
| 全程峰值与窗口边界 | 全程峰值保持 whole-run 标签；不可假装 measurement-only。缺失字段明确列出。 | 已有时序输出；可完整导出 |
| 逐测量窗口/层/GEMV/PC/角色汇总 | 每个冻结测量窗分别归档上述指标；预热只塑造状态、不计入分母。1层/4层预热对同一ROI是不同case，不能求和；entry/head_tail不归成完整层。 | 正式重放前待接入/验证 |
| 完整延迟直方图与 p99 | 新增延迟和占用 hist/count/sum/min/max，精确直方图才能计算精确p99；log2 bins只给分位区间，不从p95外推。保留原p50口径。 | 正式重放前待接入/验证 |
| 单页拖尾占比与关键页身份 | 最后一页与倒数第二页独占间隔、零拖尾、>=25%/50%比例、权重/向量及命中/遍历路径；明确总翻译跨度分母。 | 正式重放前待接入/验证 |
| TLB 驱逐后再访 | 真实替换事件、后续PIM demand、间隔分布、唯一页、测量结束尚未再访的截尾；按ASID/VPN/page-size/role分组。 | 正式重放前待接入/验证 |
| 同 PC 页号步长与局部性 | 请求、有效L1 miss、独立walk三条序列分开，单指令内部/跨指令分开；按PC/角色/4KiB子页/真实大页区分；不得照搬旧retire-order为时间顺序。 | 正式重放前待接入/验证 |
| 首次/重复遍历与突发 | 首次 demand/walk 的历史包含预热，不是模型生命周期首次；pending demand 不等于成功合并，实际 merged 另计；驱逐后访问直到回填才复位，分类可重叠。按GEMV/reduction-round/output-group分组。只复用base被动观察，不启用xor或全相联干预。 | 正式重放前待接入/验证 |
| 独立 walker 身份证据 | 保存稳定请求tag/指令/PC/ASID/角色/VPN/页大小、提交/占位/开始/完成时间和owner；完整事件以紧凑格式预算，不能无界fprintf。 | 正式重放前待接入/验证 |
| 纯观察不改变模拟结果 | 正式回放前用小gate核对开启/关闭观察器的退休顺序、原measurement计数、周期、布局与PA顺序完全一致；此处只是要求，尚未运行32B观察器。 | 正式重放前待接入/验证 |
| Oracle/优化净收益 | 基线不能生成Oracle或优化后的周期；同输入/窗口/硬件/布局的配对case才能计算delta与speedup。页大小、TLB容量、MSHR、预取策略变化均是独立实验配置，不能伪装一次运行的额外统计。 | 需独立配对运行 |

## 统一统计口径

- 主 MPKI 分母是同一测量窗退休的 CPU + 架构 PIM 指令。另列每千 PIM 的 miss，明确名称和分母；内部乘加阶段不是新的架构指令。
- 保存整数计数、分子/分母、单位和直方图，再导出比率。零分母、未采到、尚未接入和未建模均用 null/原因区分，不能代填零。
- miss、walk-path 响应、merged waiter、独立 walker 分开；互斥 owner 与非互斥 consumer 分开。
- 全局互斥周期分解之和等于总周期。每请求等待总和、entry-cycle 和并行资源 blocked cycles 不可相加为总减速；净收益要用配对运行。
- 预热与测量分开，全程峰值标 whole-run。1 层/4 层预热对应相同测量 ROI 的不同 case，不能把重复窗口相加；所选层和 entry/head_tail 不直接外推整模型。此次输入的 223,761,347 条是选中流并集，不是每个性能 case 的 MPKI 分母。
- 精确 p99 要来自可验证的同批分布；log2 直方图只给分位区间，不从 p95 推测 p99，不平均各窗口分位数。保留原生 p50/p95 定义。
- 每个 case 保留模型/输入/冻结窗口、模拟器/观察器/配置/布局摘要、身份及资源回执。主机传输/解压/wall time 单独记录，不混入模拟周期。

## 输出与接入要求

保留原始小型 output.json；统一输出 metrics.json 和 all-counters.csv。导出器遍历完整 summary，不用少量列白名单筛选，因此后续新增未知计数也保留。CSV 用 JSON pointer、JSON value 和 measurement/whole-run 范围，null 与零不混淆。coverage 会明确列出缺项；字段存在不等于实验已经验收。

使用 [collect_metrics.py](../../experiments/qwen32b-replay-metrics/collect_metrics.py)：

    python -B -X utf8 C:/pim_gemv/experiments/qwen32b-replay-metrics/collect_metrics.py <已完成的output.json> <新的导出目录>

该入口只后处理已有小 JSON，不启动模型、模拟器或服务，不读取 trace。

正式重放前，应把 8 组补充要求集成到同一入口，做开启/关闭观察器的小 gate 等价性检查，并逐个冻结窗口保存结果。只复用被动 hook，不能顺带启用旧实验的 resident promotion、xor 索引、强制 miss、walker 保护或全相联配置。当前尚未完成统一观察器接入，不能称为全部统计已可运行。

对同页、同指令和同周期事件明确排序键；请求/缺失/遍历的时间顺序不能与退休顺序混用。初次/重复访问要包含预热历史；截尾未再访事件单列。采用在线计数、直方图、紧凑 walker 身份证据；先按小 gate 估算日志体积，避免逐请求无界文本。不新增固定 RAM 停机门槛，不扩大原资源或输入预算。

## 已做的检查与边界

11 项检查通过，覆盖错误分母、未排空请求、损坏 TLB 计数、功能模型冒充时序输出、NaN、零分母、缺项及未知字段保留。只读取既有 7B 完整第 5 层的小型 output.json，核对旧回执 SHA，导出前后源文件未变。14,815 个原始叶子/空容器项和 56 项派生比率完整保留，周期、独立 walker 与 MPKI 对应旧 metrics.json。[验证回执](validation.json)

这不是 32B 性能数据，也没有重跑旧实验或扫描/hash 旧 trace/GGUF。32B 仍复用已验收真实输入，未修改模型、地址布局、窗口、硬件、Oracle、性能基线或数值门槛。参考实验的旧收益不移植给 32B；任何布局变化需新建匹配基线。

参考：[当前侧边实验方案](../llm-tlb-conflict-burst/PLAN.md) · [原统一验收](../../experiments/stage541-layer-sampling/validate_case.py) · [MSHR 请求序列](../../experiments/qwen7b-mshr-layer5/analyze.py) · [拖尾](../../experiments/llm-layer5-promotion/timing.h) · [驱逐再访](../../experiments/llm-layer5-eviction/eviction.h) · [walker/步长](../../experiments/llm-paired-pages/walks.h)。

12:44 同步：内容提交 b43b2cff1736442125ef963d11e25109f978495f 已在核对远端祖先后普通推送，独立 ls-remote 精确一致。此前 32B 输入验收 e08d5df5 和收尾 0c2a39d8 也包含在该提交祖先中并一并补同步。原网络失败记录保留，当前未启动性能重放。
