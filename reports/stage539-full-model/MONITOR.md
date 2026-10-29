# Stage539监测与接续

2026-10-29 10:08北京时间更新：指标核查提交`074165a`普通push成功并经远端精确核验，已包含此前待同步的监测删除回执。下方“仅本地/未同步”为历史状态；监测仍已删除，实验不得重跑。超大模型有时序Oracle/PTW评估尚未完成，见[MICROARCH_METRICS.md](MICROARCH_METRICS.md)，本次仅补充已有功能计数与缺项说明。

收尾同步状态：实验结果提交`4f7ca2e`已核验在GitHub，监测删除工具已确认成功；新增删除回执及后续网络失败记录因4次GitHub连接失败仍仅保存在本地。后续只需普通推送现有分支提交，不恢复实验和监测。

**2026-10-29收尾：GitHub已核验包含最终结果提交`4f7ca2ef4b7737e22580e291e385b39149bf092e`；应用工具返回`automationId=stage539, deleteStatus=deleted`，本轮监测已删除。所有实验已完成，禁止依据下方历史运行说明重启。资源和无残留进程证据仍为2026-10-28 23:08现场快照，本次没有重新运行实验或刷新服务器资源。详见[同步收尾回执](../../docs/change-log/2026-10-29-stage539-sync-close.md)。**

**最新状态（23:08核验）：12项功能回放与3项时序回放均已完成、服务器和本地验收通过；所有既有任务进程组无残留。STLB Oracle周期158,982,772，较本轮baseline下降6.5071%、加速1.069600倍。最终证据在collected-final/，此前运行说明与补记均为历史。现在仅需完成最终Git同步并删除stage539监测；不得重启任何case。**

用户明确要求开始完整模型工作集实验，既有“夜间监测、前面结束自动开始后面”的授权继续适用。本轮只接续已冻结的3个真实混合trace案例，不扩大模型/窗口/硬件参数。

- 服务器：`pim-server`；身份路径`C:/Users/feiya/.ssh/id_ed25519_codex_pim_server`，不读密钥。
- 目录：`/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage539-full-model-v1`。
- 已完成：functional/下12项32B/72B/405B全投影地址序列，独立Python计数和元素覆盖测试通过；本地145文件导出通过。不要重跑。
- 正在执行：start_replays.py控制器已启动。baseline和pim_l1首先并行，空位自动启动pim_stlb。不得启动第二控制器。启动PID2314501仅定位，须核验`/proc`启动时刻140458881、完整命令和PGID/SID；子进程从runs/full-model-*/launch.json核验。
- 资源：总RSS<8GiB，地址空间12GiB，系统MemAvailable≥32GiB，磁盘≥115GiB，本阶段新文件<512MiB，swap=0；每个完整trace回放12小时。功能序列已结束；只剩CPU2/6两个回放槽。
- 先读replay-state.json、replay-failure.json（若存在）、resources-current.json及必要日志尾部。不要读取大trace/GGUF，也不要重复hash它们。
- 新case完成后运行`python3 -B validate_replays.py <本阶段目录>`；可在不改变实验定义的前提下修复验收/导出脚本，保留失败证据。进程结束但未验收不是成功结论。
- 运行`python3 -B export_snapshot.py`导出本阶段小文件。每次创建新的本地收集目录，核验包SHA和SNAPSHOT-MANIFEST。verify_functional.py也能验证后续含完整functional/的包；本地执行`validate_replays.py <本地导出目录> replay-validation-local.json`保留最终服务器验收文件，再比较两个文件的测量字段。
- 只用Stage539同版同布局baseline计算三项周期下降、speedup、IPC、自然tag/effective miss、独立walk及合并等待。时序MPKI分母为测量窗口的所有退休指令；功能回放表的分母为PIM指令，禁止直接拼接或横比。
- 没有新完成/故障/需处理变化就保持安静。控制器丢失或触线先保存现场、核验进程，不盲目重启或重跑。不得删除历史文件或改系统设置。
- 所有三项验收完成，更新报告和CHANGELOG，普通commit/push到`codex/pim-vecmat-20261028`并核验远端，然后暂停`stage539`监测。网络失败如实标注本地已保存/GitHub未同步。只暂存本轮文件。

自动任务`stage539`为本聊天heartbeat，每30分钟触发，状态ACTIVE；服务器接续由独立控制器执行。初次创建请求缺少destination被API拒绝，补齐destination=thread后创建成功，没有重复任务。官方调度说明：[Scheduled tasks](https://learn.chatgpt.com/docs/automations?surface=app)。

进度补记：22:06 L1 Oracle结束并经服务器/本地验收，22:11已保存collected-pim-l1独立157文件快照；STLB已自动入场，baseline继续执行。两次GitHub普通push网络失败，当前本地已保存/GitHub未同步，远端最后确认e031974。后续检查先读CHECKPOINT，避免重复汇报L1完成或重复启动STLB；有新完成时再导出新目录。不要把本地导出中缺少服务器文件系统访问误判为源trace变更。

22:19进一步更新：baseline也已完成，并在collected-baseline-pair的160文件快照中独立验收。baseline/L1周期170,047,991/157,901,727，下降7.1428%、speedup1.076923。现在只剩STLB Oracle；不要再报告baseline正在运行。最新快照及活进程见CHECKPOINT.json，当前已验收2/3。上述较早进度保留为历史。

Git同步补记：第三次普通push已成功，远端精确核验为`6c780b2b6fd669027d7e06e7a115b4796ecd8f69`。代码、功能结果和baseline/L1配对已经同步；不要把前两次网络失败继续报告成当前未同步。同步回执另有后续提交。
