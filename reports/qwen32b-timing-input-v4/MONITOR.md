# 本轮接续

已创建本聊天的 10 分钟接续监测 `32b-11-4`，不得再创建同一任务的重复监测。前台脚本继续负责接收后的收尾/审核，监测先检查它的真实状态。

先读最新人类消息、CHANGELOG 顶部、AUTHORIZATION、CHECKPOINT、REPORT 和本轮日志。用户授权“同意新开 8 小时，先排障再采集”，全部工作截止 2026-11-04T09:32:00Z（北京时间 17:32）。不能重置。此轮目标是真实 32B 指令/地址时序输入，不要求 logits 数值认证，不启动正式时序矩阵。

09:50:11 已经写入唯一请求，服务 `pim-qwen32b-timing-input-v4.service` 正在运行，InvocationID `73f43b3bb5634308988a78056e37a4f3`。模型、参考、采集 binary、pintool 和窗口均沿用冻结合同。禁止重新部署、重启服务、模型、参考、接收或采集。旧 v1/v2/v3 均是保留的失败轮，不能拿旧状态当成当前状态。当前运行根为 `/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-timing-input-v4`。

服务器 actual `/proc` 身份见 capture-live.json，Windows 身份见 handshake-verified.json、windows-live.json。PID 仅用于定位；现场逐项核对完整命令、start_ticks / CreationDate 与 StartTime ticks、PGID/SID、CPU 2 和系统 cgroup。Pin 启动后同 PID/start_ticks 已 exec 为冻结 stage513-decode，另有同 cgroup 的 pind；这是正常状态。压缩与传输线程在控制器内部，不存在服务外 Python 桥。Windows SSH 使用 `-W 127.0.0.1:<本轮端口>`，必须与接收器的父子关系及握手身份一致。随机令牌只供链路认证，不得打印、提交或复制到报告。

任务 RSS 与 Windows 接收/审计没有固定 RAM 停机门槛。服务器 memory.high/max=max，swap.max/current=0，所有任务进程 VmSwap=0，AS128GiB、CPU2；整机 MemAvailable>=32GiB。仍保留磁盘>=32GiB、trace 总量<8GiB、单块<=128MiB、队列<=16MiB。新 SSH 小测试压缩 2,349 字节计入历史累计；不扫描/hash 旧模型或 trace。第一份 live 记录尚无 marker/数据帧，不能写成采集完成。

原前台窗口由 frontend-reopen1.json 定位；它会等待唯一接收器退出，然后调用 `finish-timing-input.py --service-stream` 收回本轮新小证据并执行一次 `timing_profile.py audit --service-stream`。先核验是否已有同一收尾或审计进程、once 和结果，禁止重复运行。只有传输 complete、正常 capture-exit/process-result、无本轮失败且 service transport-result=complete 才审计。审计核验 SHA/CRC/EOF、连续窗口、132 控制帧、898 GEMV、62469120 全 PIM 与 13424640 并集 PIM、唯一 tile 和全局清单。不能把 32B 全 CPU 清单说成已有独立全流比较。

如出现 failure、swap-trigger、host-memory-stop 或断流，先保存真实触发证据和完整进程身份，不重采求通过。只处置身份核验后的本任务进程，不影响其他项目。单次采集最长 6 小时（约北京时间 15:50:11）；所有计算在总截止前停止，之后仅保存现场、写结论、普通 commit/push。

只在阶段完成、新故障、同步完成或需要用户操作时通知。任务日志和小回执只暂存明确白名单，CHANGELOG 其他任务 8 行不得提交。网络失败须如实记本地已保存、GitHub 未同步；只有独立 ls-remote 与精确 HEAD 一致才算同步。不要关闭或归档聊天。
