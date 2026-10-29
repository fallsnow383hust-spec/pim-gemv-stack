# 2026-10-29 · 超大模型微架构指标缺项核查与MPKI复算

## 用户目标及范围更正

用户指出32B/72B/405B缺少具体MPKI、Oracle和PTW延迟结果。本次检查既有原始计数与实际程序，澄清哪些已经测得、哪些尚不存在。此前“15项全部完成”是12项功能回放加3项1.7B时序回放的案例验收状态，不代表超大模型微架构评估完成；该研究目标仍有工作待做。

本轮开始于分支`codex/pim-vecmat-20261028`，提交`6cf5c02a0cd2b728fa09279aa63cbbd9c976095f`。没有访问服务器、启动新实验、改资源额度、重跑功能序列或恢复旧自动监测。当前未提交的其他源码/配置变更不属于本轮，不暂存、不覆盖。

## 数据来源、改动和验收

新增`experiments/stage539-full-model/export_microarch_metrics.py`，输入为已发布的12份`evidence/raw-counts/*.jsonl`、对应合同、`functional-results.json`、`SHA256.json`及既有`functional-counts.csv`。全部为小文件，不读取或重新hash大trace/GGUF。

脚本逐文件核对原SHA清单和服务器记录，再逐token按完整矩阵顺序汇总；12份原始文件、24组逐token整数计数均与旧CSV、服务器汇总及模型合同一致。核验PIM数量、矩阵/向量请求守恒及miss层级关系。复算12组第二token的`1000×tag_miss/PIM_instructions`，并提供L1 miss/全部翻译请求及STLB miss/STLB查找的明确分母比率。

新增`reports/stage539-full-model/MICROARCH_METRICS.md`与`microarch-metrics.json`，按模型/布局/页大小完整列出12行；所有有时序Oracle、PTW延迟、独立walk、合并等待、walker活跃周期、PTE服务分布及完整decode IPC字段均为null。缺失原因单列，不能把缺失解读为零开销。报告追加有日期的范围更正，旧数据及历史结论保留。

原功能源码SHA256为`f627452dc8cc079f8b1c7ff20f3c51be0eca00c9d080009feee23fd5f98216db`；功能结果汇总SHA256为`63cd62f18f73f14ca308f03ced57519f922dbdc7763a641e0bd5ce661930d3f7`。原CSV及12份原始计数的SHA记录在新JSON中。原始模拟二进制、硬件、输入和基线没有变化；1.7B的7.14%/6.51%结果保持原适用范围，不能移植给超大模型。

## 为什么还不能给Oracle或PTW延迟

实际`tlb_stream.cc`在STLB未命中后立即填入标签，没有时钟、walker、请求队列或PTE缓存。因此现有MPKI是功能模型的标签行为，每千条PIM为分母；有时序模型会受填充时刻、端口与合并影响，不能把功能STLB miss直接当作独立walk数。

另核查实际Stage537参数化入口：它只有一个矩阵及向量基址，先展开vm_pages，每遍模板指令数限制为100万；不是已接好的全模型流式时序源。宿主当前普通源码存在历史未提交改动，所以接入判断以Stage537隔离构建脚本及其参数化扩展为依据，没有将当前普通源码冒充运行二进制。

## 待完成工作与比较边界

要得到所需指标，需要在同一时序模型中接入所有层的连续指令/地址与依赖，构造保持PTE地址和层级关系的紧凑映射，避免405B约1.97亿个4KiB权重页逐项占用宿主元数据；明确目标机容量和硬件配置后建立同版baseline/L1/STLB配对。PTW延迟须来自每个独立walk的发起/完成时间，并区分排队、合并与PTE服务层级。

采样仍需维护TLB/PWC/PTE缓存及短期队列历史，并在可完整运行的负载上验证Oracle差值误差；Stage538的窗口误差问题尚不能靠这份功能计数表消除。只有权重GEMV时序时，结论限于该组件；完整decode还需CPU和attention/KV访问及其依赖。

本轮是数据核查与报告更正，不是新一轮大模型正式实验。已完成的是指标透明化；未完成的时序接入及校准不得写成已启动或已验收。

入口：[指标表](../../reports/stage539-full-model/MICROARCH_METRICS.md)、[机器可读指标](../../reports/stage539-full-model/microarch-metrics.json)、[复算脚本](../../experiments/stage539-full-model/export_microarch_metrics.py)。本任务日志按授权普通commit/push，实际同步状态以本轮远端核验结果为准。

同步回执（2026-10-29 10:08北京时间）：本次`074165af379c875385d4d58f91284c8818557806`已普通push至`codex/pim-vecmat-20261028`，随后`git ls-remote`与本地HEAD精确一致。此次一并补同步之前`8f95c8f`、`4f1d986`、`6cf5c02`收尾记录，不再存在那些提交的网络待同步问题；历史失败经过保留。最后同步回执另作小型后续提交，不修改任何实验指标。
