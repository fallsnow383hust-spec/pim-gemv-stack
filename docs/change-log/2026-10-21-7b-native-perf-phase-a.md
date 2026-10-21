# 2026-10-21 · 7B原生测量完成与阶段A扩展

按用户批准的预算，独立Xeon仓库完成Qwen2.5-7B-Instruct全28层BF16、55 prompt、8预热+8测量、CPU2单线程实测。固定GGUF版本`c6330a330473ff2035fe5cf73d896423ab6666c2`，15,237,853,696字节，未复制/hash已有大输入或删除历史资料。

首次wall预验收7次minor fault被拒，参数不变的一次重验通过；失败保留。动态指令核验为AMX prefill/AVX-512 BF16 decode，无oneDNN。随后24perf+3wall正式窗口全部零缺页、running100%、被测进程零swap。合计STLB-miss MPKI0.02347743（同次计数），读walker活跃0.056163%，需求读walk/token16526.375，wall857.18625ms/token，最大RSS约14.285GiB。

具体源码/二进制/库/输入/计数器/模型版本与哈希、原始24份CSV及统计定义见[7B报告](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/larger-model-perf-20261021/reports/larger-models-2026-10-21/REPORT.md)。采集代码准备提交834bfcb；27进程耗时601.20秒，ROI合计184.85秒。不能称为长序列吞吐、理想TLB Oracle或纯参数量因果实验；不能与匿名大页或GEMV-only基线混算。

用户随后明确阶段A目标：真实硬件L1/STLB miss、PTW PKI、WCPI、CPI、时间，跨页大小/Footprint/输入重复。采用先固定7B与文本只换页，再换第二段同样长度的公开文本；复用此前135M/0.5B/1.7B匿名页对照作为其他Footprint，并统一从原始记录推导指标。

新计划两输入各6次gate、28次正式（5对wall、load_walk/store_walk/retired_combined各3对），共12gate+56正式。两臂同匿名加载，实际THP权重覆盖≥95%；保留24GiB地址空间、56GiB磁盘、32GiB系统可用内存、单进程/180秒/256MiB目录预算。旧local.json和全局THP不改，旧mmap数据不能计算本轮THP加速比。

WCPI=WALK_ACTIVE/instructions，不是活动占比或stall CPI；PTW PKI=WALK_COMPLETED/instructions×1000。一级未命中路径STLB接住/walk分别展示，路径和只是代理而非精确全部L1 miss。新增指标测试后Linux25项通过，Windows23项通过、2项跳过。阶段A当下已开始预验收，尚未完成正式矩阵；结果后续追加。PIM Stage533和完整LLM Virtuoso Oracle未启动。

本项目本轮准备日志已普通推送`codex/larger-native-budget-20261021`的0009dcf；native准备代码已推送`codex/larger-model-perf-20261021`的834bfcb。当前结果和阶段A代码的后续同步状态以本次收尾记录为准。

## 同日阶段A完成记录

两段公开输入均完成6次gate和28次正式运行，合计12次预验收、56次正式（36份perf原始CSV、20次纯wall）。全部正式样本零minor/major fault、零被测进程swap、PMU running=100%，THP权重覆盖99.9981176%、4k为0%。完整原始CSV与JSON重解析一致、重复矩阵和页覆盖检查通过；launcher已退出。

7B输入A：4k/THP为830.2025/795.9700ms/token，五对耗时减少中位数4.26349%，读写合计STLB-miss MPKI为0.02102885/0.00026581。输入B：826.03275/792.579625ms/token、4.00868%、0.02116355/0.00026914。读PTW PKI、WCPI、L1路径代理、CPI、写方向和所有逐次计数同时保存。两段输入保持55 prompt、8预热+8测量，不涉及长上下文或高并发。

新增正式进程累计1442.87秒，其中decode ROI合计363.37秒。既有135M/0.5B/1.7B的页策略数据只重新推导指标，未重新运行；耗时分别增加2.46431%、减少3.03615%、减少5.87399%，负收益未被筛掉。各条件只和自己的同版匿名4k基线配对，不与7B旧mmap或模拟器混算加速比。大页效果不等于纯翻译收益，当前数据不足以证明页表遍历主导耗时。

代码准备版本79159b2，page-policy二进制SHA256 `29d23015725129799e72840e7a792a247b0b358bc8403cfa4f6ad5fb2cb61b31`；Linux25项检查通过。新增导出器和报告初始提交4b29509，随后以17d3715修正CSV的Git换行归一化问题：仅本报告目录保留原始字节，355个小文件的工作区及Git归档SHA256均验证通过，不改变数值。最终本地native分支为`codex/larger-model-perf-20261021`、提交`17d37153523e3c797b04f8db026893c7e5824a7f`。

报告位于独立仓库`reports/phase-a-2026-10-21/REPORT.md`，含comparison.csv、每条件phase-a-metrics.json、36份原始CSV、gate/页覆盖/内存证据、来源哈希。模型未复制或重hash；结束后磁盘空闲约58.413GiB，native目录约157.83MiB，获批24/56/32GiB及256MiB边界复查通过。

先前native的79159b2与本项目4cf5522普通push都因GitHub连接/低速超时失败；公开站点复查仍超时。本条写入时本地已保存、GitHub未同步最新结果；收尾将再尝试普通push并明确实际结果。此前834bfcb/0009dcf仅为已推送的准备版本，不代表完整报告已上云。完整LLM Virtuoso Oracle和PIM Stage533正式实验仍未启动。

收尾核验：native本地及服务器已对齐17d3715，服务器工作区干净；部署前的本轮未提交文件保存在服务器stash `1f4ff30f3665571364569fb399403c3a3dd820c6`，所有ignored运行目录保留。服务器报告355项SHA256和导出器源码哈希均匹配。native推送17d3715再次低速超时，本项目推送3b9a060连接被重置，故最新结果/日志仍为本地已保存、GitHub未同步；没有force push或向服务器传送认证信息。
