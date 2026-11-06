# 本轮完整接续合同

先读最新人类消息、CHANGELOG顶部、本目录AUTHORIZATION/CHECKPOINT/REPORT、最近readiness、previous-failure-independent与publication。2026-11-06用户“继续跑”授权已诊断故障后的单次新尝试，沿用本人认证后实际受保护服务启动起2小时（传输/验收计入、不重置）。仅head_tail-warm4；旧13项已验收，旧失败/once保留。不是继续已经失败的旧服务。

当前未部署，报告session子目录不存在，服务not-found。先核当前实际状态，不能因旧CHECKPOINT启动重复进程。准备程序：C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe -B C:/pim_gemv/experiments/qwen32b-replay/prepare_retry_20261106.py --observe。每轮三次间隔10秒；当前服务器余量不足时保持安静。--prepare本身会重复这次只读准入并仅在均>=50GiB且磁盘>=32GiB后首次部署；无须再次询问实验授权。若session目录已存在则先检查部署回执与真实现场，禁止盲目再次prepare。脚本与离线测试已准备，原门禁及13项不重跑。

仅在准入合格后执行一次--prepare；它保留新旧walker两端尺寸预算、512MiB（新两端256+余量256）及原输入6573679297B，总计<8GiB，包括旧partial15867904B，不扫描旧trace/GGUF。11月5日故障独立核验并要求无新增walker。核session/deployment-independent-check及11小文件和binary SHA后，可尝试一次新start_service.py --noninteractive；需要本人sudo时，只打开一个session/start-authorized-finalcase.cmd交互入口并请求本人认证。禁止重复认证连接。本人认证后还会三次检查50GiB启动余量，控制器激活时再次单次核验；然后按新Invocation/真实start clock接收并自动启动唯一sender，不手动重复。如服务已启动而入口断开，先现场核验证据，只有无sender/once/dispatch残留才使用auth_entry.py --dispatch-existing。

服务器根/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-retry-20261106-v1，单位pim-qwen32b-retry-20261106.service，端口17740。SSH pim-server，身份C:/Users/feiya/.ssh/id_ed25519_codex_pim_server，不读身份文件；不打印/提交replay-session.key。system.slice/xfy，memory.high/max=max（RSS只观察），swap.max/current0、VmSwap0、AS128GiB、主机可用>=32GiB、磁盘>=32GiB、CPU2输入/CPU6模拟器、队列<16MiB、保留trace<8GiB、块<=128MiB。无服务器完整trace。不改其他项目，不开Oracle/优化矩阵或模型/参考/采集。

启动后保存新真实Invocation、activation-window绝对截止、/proc完整命令/start_ticks/PGID/SID/CPU/cgroup/limits及实际memfd SHA；Windows sender/SSH/auth按CIM CreationDate与StartTime分别ticks及完整命令/CPU2核验，PID只定位。启动期间旧empty-cmdline不据此重启，实际exec后补证。emitted只为输入传输数量，不等于退休或完成比例。

新case只有服务result validated、producer complete、sim退出0且本地sender-result validated/SSH0才收回小输出/observer/metrics/job/config/launch/result/SHA与本项resource证据；独立核两端摘要，重算旧+新两端walker/待收副本+256MiB总预算，单walker<128MiB，16uint64/128B一行。审计CPU2，只一次audit_completed.py <session/accepted/head_tail-warm4> <session/settings.json> <session/jobs.json>，先核同类审核进程/已有independent-audit；再collect_metrics.py <output.json> <export目录>全字段导出。旧9+cont1四项与本项并集计数。预热仅敏感性；不与旧32GiB算speedup；旧数值失败保留，32B全CPU未独立全流核验，observer缺独立output-group/驱逐唯一页按角色再访/全部资源竞争因果边，请求周期和不等于净全局损失。

任何新故障保留触发样本与真实身份，不自动重试；窗口到期停计算及新审核，只保存证据/结果/退出并同步。只处置核实本任务身份的进程。普通commit/push本任务小文件，排除会话材料/大输入/walker及CHANGELOG其他8行，先核索引与远端祖先，独立ls-remote精确HEAD才算同步。无变化安静，仅阶段完成、新故障、同步或必需本人操作通知。完成或明确失败收尾后删除本轮单个监测，不归档聊天。
