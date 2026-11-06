# 本轮完整接续合同

## 2026-11-06 16:19 最终收尾：输入EOF，两端工作进程退出

原控制器16:18:18自行检测sender closed before frame completion，执行原有失败清理，模拟器退出-15；16:18:43服务器无本任务进程/17740连接，16:19:15Windows成功CIM核验无工作进程，仅空认证CMD保留。此前被拒绝的终止脚本从未执行，停止确认已无必要。全部2780资源样本无内存/磁盘/swap违规；无producer/output/observer，walker0B，仍13/14。此次单次授权尝试已失败，不自动重跑。唯一监测32b已删除，聊天未归档。见[最终日志](../../docs/change-log/2026-11-06-qwen32b-transport-failure-close.md)及failure-final-1618/verification.json。以下为历史记录。

## 2026-11-06 16:08 继承聊天接管：发送失败、服务器尚待退出

唯一32b十分钟监测已迁至继承聊天01a1afe0-69a9-7f33-b14f-0bd28fc836b7。16:02:13发送器BrokenPipe，SSH255且报告Connection reset；正式结果仍13/14。16:08:54原控制器和模拟器身份、实际memfd SHA及资源核验通过，但模拟器在等待输入，无producer/result/output/observer，walker0B。2218资源样本无运行守卫违规，连接重置的根因未确定。Windows发送/转发均退出，仅原认证空CMD保留。

自动审批拒绝身份限定终止操作，终止未执行，用户确认待回复；监测继续只读，原17:31:55.609566截止不变，不自动重试。详细证据及待办见[接管失败日志](../../docs/change-log/2026-11-06-qwen32b-takeover-transport-failure.md)与failure-evidence-takeover/verification.json。以下段落为历史记录。


## 2026-11-06 15:39追加：最后一项已开始运行

已部署11份小文件并独立核两端SHA，预算7,848,079,553B小于8GiB（包括原输入、旧两端walker、新两端256MiB及额外256MiB）。本人认证后服务实际启动北京时间15:31:55.609565，绝对截止17:31:55.609565，InvocationID d29b75dabc3c4d64a9928fb99e55ae76。认证后三次可用内存均约58GiB，swap0。

最初Windows发送子进程在导入stream_native之前失败：新session子目录多一层，但ROOT仍取parents[2]。未读取输入，无sender.once，服务端没有runs/active/result/失败和模拟器。保留原send.py、manifest、stderr、entry-failure和dispatch.once；只将路径定位改为parents[3]并更新对应sender摘要，两端独立复核，补充真实session导入测试。控制器、作业、设置、重放/发送主体不变，服务未重启、截止不重置。向同一等待服务首次正式派发，模拟器现在已运行；不是重跑失败的性能case。首次发送器启动回执写入又遇PowerShell布尔值语法错误，仅重新读取实际进程保存回执，没有再启动进程。

15:38现场核验：控制器3878625/start_ticks216111941/CPU2；模拟器3880134/start_ticks216145255/CPU6，实际memfd SHA为冻结081e0425…55da3，cgroup/AS128GiB/swap0符合。Windows sender59888、SSH39984均完整命令与CreationDate/StartTime双ticks核验CPU2。PID仅定位，后续以实际完整身份为准。见identity-verification-start.json、windows-live-start.json、sender-path-fix.json。阶段仍13/14，不以emitted替代退休或完成。旧段落是准备时的历史。


先读最新人类消息、CHANGELOG顶部、本目录AUTHORIZATION/CHECKPOINT/REPORT、最近readiness、previous-failure-independent与publication。2026-11-06用户“继续跑”授权已诊断故障后的单次新尝试，沿用本人认证后实际受保护服务启动起2小时（传输/验收计入、不重置）。仅head_tail-warm4；旧13项已验收，旧失败/once保留。不是继续已经失败的旧服务。

当前未部署，报告session子目录不存在，服务not-found。先核当前实际状态，不能因旧CHECKPOINT启动重复进程。准备程序：C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe -B C:/pim_gemv/experiments/qwen32b-replay/prepare_retry_20261106.py --observe。每轮三次间隔10秒；当前服务器余量不足时保持安静。--prepare本身会重复这次只读准入并仅在均>=50GiB且磁盘>=32GiB后首次部署；无须再次询问实验授权。若session目录已存在则先检查部署回执与真实现场，禁止盲目再次prepare。脚本与离线测试已准备，原门禁及13项不重跑。

仅在准入合格后执行一次--prepare；它保留新旧walker两端尺寸预算、512MiB（新两端256+余量256）及原输入6573679297B，总计<8GiB，包括旧partial15867904B，不扫描旧trace/GGUF。11月5日故障独立核验并要求无新增walker。核session/deployment-independent-check及11小文件和binary SHA后，可尝试一次新start_service.py --noninteractive；需要本人sudo时，只打开一个session/start-authorized-finalcase.cmd交互入口并请求本人认证。禁止重复认证连接。本人认证后还会三次检查50GiB启动余量，控制器激活时再次单次核验；然后按新Invocation/真实start clock接收并自动启动唯一sender，不手动重复。如服务已启动而入口断开，先现场核验证据，只有无sender/once/dispatch残留才使用auth_entry.py --dispatch-existing。

服务器根/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-retry-20261106-v1，单位pim-qwen32b-retry-20261106.service，端口17740。SSH pim-server，身份C:/Users/feiya/.ssh/id_ed25519_codex_pim_server，不读身份文件；不打印/提交replay-session.key。system.slice/xfy，memory.high/max=max（RSS只观察），swap.max/current0、VmSwap0、AS128GiB、主机可用>=32GiB、磁盘>=32GiB、CPU2输入/CPU6模拟器、队列<16MiB、保留trace<8GiB、块<=128MiB。无服务器完整trace。不改其他项目，不开Oracle/优化矩阵或模型/参考/采集。

启动后保存新真实Invocation、activation-window绝对截止、/proc完整命令/start_ticks/PGID/SID/CPU/cgroup/limits及实际memfd SHA；Windows sender/SSH/auth按CIM CreationDate与StartTime分别ticks及完整命令/CPU2核验，PID只定位。启动期间旧empty-cmdline不据此重启，实际exec后补证。emitted只为输入传输数量，不等于退休或完成比例。

新case只有服务result validated、producer complete、sim退出0且本地sender-result validated/SSH0才收回小输出/observer/metrics/job/config/launch/result/SHA与本项resource证据；独立核两端摘要，重算旧+新两端walker/待收副本+256MiB总预算，单walker<128MiB，16uint64/128B一行。审计CPU2，只一次audit_completed.py <session/accepted/head_tail-warm4> <session/settings.json> <session/jobs.json>，先核同类审核进程/已有independent-audit；再collect_metrics.py <output.json> <export目录>全字段导出。旧9+cont1四项与本项并集计数。预热仅敏感性；不与旧32GiB算speedup；旧数值失败保留，32B全CPU未独立全流核验，observer缺独立output-group/驱逐唯一页按角色再访/全部资源竞争因果边，请求周期和不等于净全局损失。

任何新故障保留触发样本与真实身份，不自动重试；窗口到期停计算及新审核，只保存证据/结果/退出并同步。只处置核实本任务身份的进程。普通commit/push本任务小文件，排除会话材料/大输入/walker及CHANGELOG其他8行，先核索引与远端祖先，独立ls-remote精确HEAD才算同步。无变化安静，仅阶段完成、新故障、同步或必需本人操作通知。完成或明确失败收尾后删除本轮单个监测，不归档聊天。
