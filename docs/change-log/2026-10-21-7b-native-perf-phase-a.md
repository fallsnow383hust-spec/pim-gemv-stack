# 2026-10-21 · 7B原生测量完成与阶段A扩展

按用户批准的预算，独立Xeon仓库完成Qwen2.5-7B-Instruct全28层BF16、55 prompt、8预热+8测量、CPU2单线程实测。固定GGUF版本`c6330a330473ff2035fe5cf73d896423ab6666c2`，15,237,853,696字节，未复制/hash已有大输入或删除历史资料。

首次wall预验收7次minor fault被拒，参数不变的一次重验通过；失败保留。动态指令核验为AMX prefill/AVX-512 BF16 decode，无oneDNN。随后24perf+3wall正式窗口全部零缺页、running100%、被测进程零swap。合计STLB-miss MPKI0.02347743（同次计数），读walker活跃0.056163%，需求读walk/token16526.375，wall857.18625ms/token，最大RSS约14.285GiB。

具体源码/二进制/库/输入/计数器/模型版本与哈希、原始24份CSV及统计定义见[7B报告](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/larger-model-perf-20261021/reports/larger-models-2026-10-21/REPORT.md)。采集代码准备提交834bfcb；27进程耗时601.20秒，ROI合计184.85秒。不能称为长序列吞吐、理想TLB Oracle或纯参数量因果实验；不能与匿名大页或GEMV-only基线混算。

用户随后明确阶段A目标：真实硬件L1/STLB miss、PTW PKI、WCPI、CPI、时间，跨页大小/Footprint/输入重复。采用先固定7B与文本只换页，再换第二段同样长度的公开文本；复用此前135M/0.5B/1.7B匿名页对照作为其他Footprint，并统一从原始记录推导指标。

新计划两输入各6次gate、28次正式（5对wall、load_walk/store_walk/retired_combined各3对），共12gate+56正式。两臂同匿名加载，实际THP权重覆盖≥95%；保留24GiB地址空间、56GiB磁盘、32GiB系统可用内存、单进程/180秒/256MiB目录预算。旧local.json和全局THP不改，旧mmap数据不能计算本轮THP加速比。

WCPI=WALK_ACTIVE/instructions，不是活动占比或stall CPI；PTW PKI=WALK_COMPLETED/instructions×1000。一级未命中路径STLB接住/walk分别展示，路径和只是代理而非精确全部L1 miss。新增指标测试后Linux25项通过，Windows23项通过、2项跳过。阶段A当下已开始预验收，尚未完成正式矩阵；结果后续追加。PIM Stage533和完整LLM Virtuoso Oracle未启动。

本项目本轮准备日志已普通推送`codex/larger-native-budget-20261021`的0009dcf；native准备代码已推送`codex/larger-model-perf-20261021`的834bfcb。当前结果和阶段A代码的后续同步状态以本次收尾记录为准。
