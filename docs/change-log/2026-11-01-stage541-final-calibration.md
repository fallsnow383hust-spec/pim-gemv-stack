# 2026-11-01：Stage541全部完成与最终校准

用户目标：在原输入、选层、前1/4层连续预热、硬件及限额内补齐48个从未运行7B case，独立验收120正式＋2gate、形成最终误差报告并双份保存日志；保留失败和负收益，不改变定义追求通过。此前119正式＋2gate，本轮最后head_tail前4层预取于20:49:01完成，控制器写ALL_CASES_VALIDATED；collector于20:49:16完成本地回收后自行退出。最终1.7B60/60、7B60/60、两入口等价性gate通过，执行工作全部结束。

最后case为37,221,195周期、IPC0.202931475，对自身同条件37,353,941 baseline减少0.355373%，需求walk均值109.693197周期。独立SHA、原始守恒、输入/布局配对、资源与子进程退出均通过。完整七单元加权后，7B前4层预取为448,177,042周期，对完整448,403,327周期误差−0.050465%；采样收益0.145739%，完整收益0.056976%，误差+0.088763个百分点，超过0.05个百分点收益门槛，且样本未保持完整参考低于0.1个百分点的中性分类。

最终结论：[FINAL_REPORT.md](../../reports/stage541-layer-sampling/FINAL_REPORT.md)给出全部16条件的周期、IPC、收益误差、baseline MPKI/walk、收益排序及边界。1.7B前1/4层全部校准通过，最大周期误差0.342416%、收益误差0.227287个百分点。7B周期最大误差0.066047%，baseline和PIM L1/STLB Oracle通过；pc_role_stride前1/4层的收益误差+0.095927/+0.088763个百分点及中性分类均失败。共2个条件各含2个失败标志，不是4个失败case；顺序L1>STLB>预取保持不能证明微小预取收益可靠。失败保留，不追加预热、扩窗、换层或重跑；Stage542既有176正式＋4gate及6项收益误差失败原样保留，不重启。

新增experiments/stage541-layer-sampling/audit_final.py仅做离线小证据审计，不启动实验、不读trace/GGUF。它独立从原始output计数用精确有理数扩展权重汇总，再计算MPKI、walk均值、收益和误差；共享validate_case用于守恒及硬件合同验证，未复用summarize.py的聚合计算。运行验证全部122个case和16组加权结果，与collector一致；未平均速度比或各样本walk均值。7B七单元系数仍1/1/8/9/9/1/1，每个干预均用自身同输入、同布局、同预热baseline。代码与实验定义的边界明确：只新增验证和报告，运行源码/配置/数据合同未改。

全量本地/远端1220个指定小文件SHA逐一匹配，120正式＋2gate的binary/config/output/producer来源、原始守恒、语义输入身份与布局一致；等价性gate与旧期待测量对象严格一致。20,355份已完成case资源记录：最低MemAvailable35.531204GiB，最高RSS＋RAM3.582400GiB，最高RAM389.606919MiB，最高单进程AS3.755268GiB，任务进程swap均0。资源记录证明已完成case符合限额，不覆盖或删除旧guard-failure/failure历史。

收尾：21:00后完整/proc核验244个历史producer/simulator身份均不再存在，无本RAM根关联进程；Windows原collector PID13376实际不存在，且无同路径collector_loop/collect_once。systemd-run --collect临时服务已回收，LoadState=not-found、cgroup不存在；此后systemctl默认MemorySwapMax=infinity不是仍运行服务的限制放宽。运行中最近现场memory.swap.max/current均0、无OOM。专属journal记载9h 8min 57.492s墙钟和5.1G cgroup内存峰值；该口径与采样RSS＋RAM不同，分别保留。总预算为旧89896＋本次32937.492＝122833.492秒，约34.12h，小于72h且包含归档等待，没有重置预算。

14个新样本的已有collector SHA回执与本地stat大小匹配，总计2,335,186,428字节、最大361,912,843字节，满足8GiB与384MiB限额；没有重新读取/hash大输入。服务器cache样本trace均已由既有SHA确认流程释放，只剩小job/producer元数据；未额外删除历史。服务器新增持久文件仍0，CPU2/6、full_pages、2组、96周期、128B及既有共享流量抽象不变。binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493；各配置与输入元数据SHA见审计。旧结果仅按各自同条件baseline比较。

来源：[全量审计](../../reports/stage541-layer-sampling/milestones/final-audit-20261101.json)、[远端小文件/进程](../../reports/stage541-layer-sampling/milestones/final-remote-evidence-20261101.json)、[服务退出](../../reports/stage541-layer-sampling/milestones/final-service-exit-20261101.json)、[样本回执/本地退出](../../reports/stage541-layer-sampling/milestones/final-archive-and-local-exit-20261101.json)、[最后case](../../reports/stage541-layer-sampling/milestones/qwen7b-head-tail-final-stride-20261101-2100.json)。结论只限当前真实全层1+1 decode和当前布局/抽象，不认证长上下文、稳态、多case并行、真实PIM硬件或32B/72B/405B；没有扩大实验范围。

发布：本地起始HEAD 5356309c78cc96cce9870f905173c9caa317d829，分支codex/pim-vecmat-20261028，21:00远端预检仍2556ddf3fca8ae43d54f828310fc5dc31d5484d4，须补齐之前本地日志。仅暂存本任务验证器、最终报告/稳定检查点和小证据，普通commit/push并独立核验；不force，不混入其他工作区及CHANGELOG的8行改动。MONITOR已写明计算完成、禁止恢复进程，若网络失败仅继续发布收尾。全部最终文档同步并核验后才删除stage541-7b；校准失败不妨碍如实完成实验，但不宣称校准全通过。

21:09发布补记：最终内容已提交3deb31a7be3d87d9f23e0aa3c5dc9254567fb0a8，27个任务文件。全部1098个已提交原始证据Git blob与远端来源字节/SHA一致（122份资源长日志不纳入Git，验收摘要与SHA保留）。普通push采用仅此命令HTTP/1.1后仍curl55连接重置退出1，独立ls-remote明确远端仍2556ddf，故**本地已保存、GitHub未同步**；Everything up-to-date错误尾行不作为成功。完整回执见milestones/publication-final-20261101.json，未改永久Git配置或凭据。

21:11监测补记：经应用工具将同一stage541-7b改为“Stage541最终结果同步收尾”，读回ACTIVE、同聊天、每30分钟；提示词明确120＋2已完成、只允许普通发布和结束核验，禁止恢复控制器/collector或重跑，保留两种预取校准失败。回执为milestones/final-automation-publication-only-20261101.json，未新增自动化。继续尝试一次仅当前Git命令的HTTP/1.1及64MiB POST缓冲传输设置，改善连接中断时的上传方式；不改实验、永久网络配置或授权范围。最终以独立远端核验为准。

21:12重试结果：发布与监测回执已提交82780555e7f6f8a52a24259e977e89b85f224804；临时HTTP设置下普通push仍低速超时退出128，后续独立ls-remote又因443连接失败（22434ms）退出128，未确认远端前进。详细回执publication-final-retry-20261101.json保留；**本地已保存、GitHub未同步**。本轮停止重复网络尝试，已有同一30分钟监测仅继续发布收尾，不删监测、不恢复计算；不需要用户重复授权实验或日志同步。

21:30同步完成：先核验远端2556ddf为当前20c3670祖先，再普通push成功；独立ls-remote精确读回20c367072b02bb68cf99407859122759675a01bf。最终报告、全部小结果及先前积压日志已在本地/GitHub两边保存，当前状态不再是未同步。传输只使用单命令HTTP/1.1/64MiB缓冲，未改永久配置、凭据或实验定义。回执milestones/publication-final-20261101-2130.json保留完整返回；历史失败记录不覆盖。

21:31退出复核：服务器actual_controller=null、processes=[]，当前state无活动case；Windows原PID13376不存在且collector_loop/collect_once列表为空。来源为milestones/resume-live-20261101T133140Z.json与final-local-no-residual-20261101-2130.json。没有重启、恢复收集、重跑、删除历史或读取/hash大输入。仅暂存本轮发布说明和小回执，保留CHANGELOG另8行及其他工作区改动；这批回执普通同步并独立核验后按原授权删除stage541-7b，不关闭聊天。

21:34全部收尾：发布说明与退出证据提交e039a8dc4c49fe01de07b5477ba30f2ffc5579d1普通push成功，独立ls-remote精确匹配，回执publication-final-confirmed-20261101.json。满足全部条件后通过应用automation_update删除stage541-7b，返回deleteStatus=deleted；只读确认其automation.toml不存在。删除回执final-monitor-deleted-20261101.json保留应用返回和前置发布/退出证据。没有关闭/归档聊天、重启实验或改变校准结论。本收尾记录和删除回执再次普通同步并核验，历史网络失败记录保持原样。
