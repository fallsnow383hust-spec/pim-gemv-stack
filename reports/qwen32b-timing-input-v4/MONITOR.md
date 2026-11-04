# 本轮接续与收尾

本轮唯一真实采集和同一输入的完整性验收均已完成。最终报告及 GitHub 未同步状态已保存；既有监测 32b-11-4 已删除并验证不存在（见 automation-removal.json）。本轮计算与监测已收尾；不得启动服务、模型、参考、接收器、采集、前台 finish 或任何新的审核。不要关闭或归档聊天。

先读最新人类消息、CHANGELOG 顶部、docs/change-log/2026-11-04-qwen32b-capture-complete-audit-schema.md、AUTHORIZATION、CHECKPOINT、REPORT、timing-input-acceptance.json、closeout-verification.json、server-closeout.json、audit-state-current.json 与 publication 记录。用户授权“同意新开 8 小时，先排障再采集”，原截止 2026-11-04T09:32:00Z（北京时间 17:32），没有重置。此轮目标为真实 32B 指令/地址时序输入，数值认证不作门槛，正式时序矩阵未启动。

唯一采集 09:50:11 启动、11:07:13 正常退出，系统服务 pim-qwen32b-timing-input-v4.service、原 InvocationID 73f43b3bb5634308988a78056e37a4f3。服务器根 /home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-timing-input-v4；SSH pim-server 仍用原身份文件，不读密钥。11:36 独立检查实际 /proc 和 systemd：inactive、MainPID 0、无本任务进程/新故障。旧 capture-live 和 PID 仅为运行历史，不能把结束后的 inactive 当成新故障或重启理由。

原 Windows 接收器与自动收尾均退出。最终审核命令为 timing_profile.py audit --service-stream --resume-record-schema-audit，11:23 启动身份见 audit-record-schema-launch.json（历史 PID 15976、CIM ticks 639293593847682550、StartTime ticks 639293593847682555、CPU 2）。11:34 已通过并退出，audit-state-current.json 记录无该审核或其他本任务计算/接收/审核进程。保留的前台 PowerShell 控制台不表示任务仍在运行，不处置其他项目或用户窗口。

完整输入验收核对：223,761,347 条记录（CPU 210,336,707、PIM 13,424,640）、132 控制帧、898 GEMV 边界及 62,469,120 全 PIM 规模、连续窗口、唯一 tile、矩阵/向量全局清单、28 块 SHA、压缩/解压 SHA 和 gzip CRC/EOF。原始流 SHA256 6c5504bec02890b213990755c047c590fc653be0cca7048a3aa717d102e187d6。32B 全 CPU 清单没有独立全流比较；CPU 2/线程 0 身份来自严格 marker sidecar、零违规计数及运行现场，不声称逐条指令携带独立身份字段。旧小模型筛选通过/严格数值失败保留，本轮无数值认证、代表性误差或性能结论。

任务及 Windows 接收/审核均无固定 RAM 配额；原服务器 memory.high/max=max、swap.max/current=0、VmSwap=0、AS128GiB、CPU2、整机可用>=32GiB、磁盘>=32GiB，2,312 资源样本（磁盘289次）通过。保留 trace 累计 6,573,679,297 字节 <8GiB，新输入 3,716,156,622 字节/28块，块<=128MiB、队列<=16MiB，服务器没有保存整份 trace。源码/二进制/模型/窗口未因审核修复改变；不能扫描/hash 旧模型或 trace，不打印/提交 transport-secret.bin。

两份旧审核 failure/once 及第一次不完整修复补丁归档全部保留。它们是已定位的验收程序格式错误，不能当作当前采集/审核故障。15 项回归和三类真实记录前缀小检查通过后，最终全流审核通过；不要删锁、补采或重复审核。

按 AGENTS 仅暂存本任务小代码、日志和回执；资源 JSONL 使用小压缩归档，模型和 trace 块不入 Git。分支 codex/pim-vecmat-20261028，CHANGELOG 其他任务 8 行不得提交。核对远端祖先后普通 push，独立 ls-remote 精确匹配当前 HEAD 才算同步；失败如实记录“本地已保存、GitHub 未同步”，禁止 force 或擅自合并默认分支。GitHub 443 连接失败，最终结果提交 e08d5df5230d50996a0d1b63ae924f544d443508 及后续收尾提交目前只在本地；此前远端精确核验 85ab09338142f02d07eab3b705d915652f8b5c88 不是最终结果。后续连接恢复才补做普通同步，不重建监测或启动计算。聊天不关闭或归档。

12:44 同步恢复更正：GitHub 连接恢复，核对远端祖先后已普通推送；独立 ls-remote 精确确认 b43b2cff1736442125ef963d11e25109f978495f，其中包含最终验收 e08d5df5 与收尾 0c2a39d8。此前“本地已保存、GitHub 未同步”为当时状态，现已补同步，失败回执仍保留。监测继续保持已删除，无重新采集或审核。原始查询/推送回执见 reports/qwen32b-replay-metrics/publication.json。
