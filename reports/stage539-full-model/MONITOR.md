# Stage539监测与接续

用户明确要求开始完整模型工作集实验，既有“夜间监测、前面结束自动开始后面”的授权继续适用。本轮只接续已冻结的3个真实混合trace案例，不扩大模型/窗口/硬件参数。

- 服务器：`pim-server`；身份路径`C:/Users/feiya/.ssh/id_ed25519_codex_pim_server`，不读密钥。
- 目录：`/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage539-full-model-v1`。
- 已完成：functional/下12项32B/72B/405B全投影地址序列，独立Python计数和元素覆盖测试通过；本地145文件导出通过。不要重跑。
- 正在执行：start_replays.py控制器已启动。baseline和pim_l1首先并行，空位自动启动pim_stlb。不得启动第二控制器。启动PID2314501仅定位，须核验`/proc`启动时刻140458881、完整命令和PGID/SID；子进程从runs/full-model-*/launch.json核验。
- 资源：总RSS<8GiB，地址空间12GiB，系统MemAvailable≥32GiB，磁盘≥115GiB，本阶段新文件<512MiB，swap=0；每个完整trace回放12小时。功能序列已结束；只剩CPU2/6两个回放槽。
- 先读replay-state.json、replay-failure.json（若存在）、resources-current.json及必要日志尾部。不要读取大trace/GGUF，也不要重复hash它们。
- 新case完成后运行`python3 -B validate_replays.py <本阶段目录>`；可在不改变实验定义的前提下修复验收/导出脚本，保留失败证据。进程结束但未验收不是成功结论。
- 运行`python3 -B export_snapshot.py`导出本阶段小文件。每次创建新的本地收集目录，核验包SHA和SNAPSHOT-MANIFEST。verify_functional.py也能验证后续含完整functional/的包；再本地执行validate_replays.py并与服务器结果对比。
- 只用Stage539同版同布局baseline计算三项周期下降、speedup、IPC、自然tag/effective miss、独立walk及合并等待。时序MPKI分母为测量窗口的所有退休指令；功能回放表的分母为PIM指令，禁止直接拼接或横比。
- 没有新完成/故障/需处理变化就保持安静。控制器丢失或触线先保存现场、核验进程，不盲目重启或重跑。不得删除历史文件或改系统设置。
- 所有三项验收完成，更新报告和CHANGELOG，普通commit/push到`codex/pim-vecmat-20261028`并核验远端，然后暂停`stage539`监测。网络失败如实标注本地已保存/GitHub未同步。只暂存本轮文件。

自动任务`stage539`为本聊天heartbeat，每30分钟触发，状态ACTIVE；服务器接续由独立控制器执行。初次创建请求缺少destination被API拒绝，补齐destination=thread后创建成功，没有重复任务。官方调度说明：[Scheduled tasks](https://learn.chatgpt.com/docs/automations?surface=app)。
