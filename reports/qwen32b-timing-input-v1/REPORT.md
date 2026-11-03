# 32B 实际混合轨迹单次采集

**本轮已结束。** 北京时间 15:50:27，Windows 可用物理内存降至 7.83 GiB，接收器停止。所选数据流收到 0 帧，未能评估 32B 地址翻译周期。以下按时间保留部署和启动经过。[终止核验](capture-closeout.json) · [终止记录](../../docs/change-log/2026-11-03-qwen32b-timing-input-memory-stop.md)

2026-11-03 北京时间 15:10，按用户指令执行 `timing-input-v1`。目标是从真实 Qwen2.5-32B-Instruct BF16 运行中取得固定窗口内交织的 x86 和 PIM 指令、虚拟地址和依赖，供后续地址翻译时序回放使用。输入、窗口及预热依据[单次授权](AUTHORIZATION.json)和[采集参数](../qwen32b-timing-design-20261103/capture-plan.json)。本次沿用 20:23 截止。

已部署到服务器独立目录 `qwen32b-timing-input-v1`。本地逐项比对了服务器上的九份小文件摘要。启动器复核了原模型接收回执、文件身份、65,535,969,216 字节大小、冻结采集程序和 Pin 工具摘要。现场检查未发现模型持有者或本轮旧进程。Windows 可用物理内存约 9.45 GiB，服务器可用内存约 55.81 GiB，磁盘可用约 37.40 GiB。[部署及资源限制](deployment-check.json)

北京时间 15:16，非交互启动已返回 `sudo: interactive authentication is required`，复核系统服务为 inactive，MainPID 为 0，尚无 once 或采集请求。此时真实运行仍等待管理员终端认证。[服务回执](service-observation.json)

操作员在 Windows PowerShell 运行以下命令一次并在终端输入 sudo 密码。服务启动后，同一前台命令会核对系统服务的 InvocationID、控制器及传输桥的真实身份、Windows 接收器和 SSH 身份、CPU 2 和内存限制，再原子提交单次采集请求。保持终端打开直到显示验收结果。

```powershell
C:\pim_gemv\experiments\qwen32b-capture\start-timing-input.cmd
```

采集沿用 55 个提示 token、1 个预热和 1 个测量 token，按冻结窗口传 selected 流，独立 CPU 数值参考和 logits 导出已从本轮去除。接收端退出后，前台程序限量取回该轮的小文件，复核 SHA 和服务器退出状态。成功流交给独立结构审计，失败流保留现场。本次部署预检及本地七项回归已通过；真实帧、结构验收及周期结果尚待实际运行。

## 2026-11-03 北京时间 15:25 · 实际采集已启动

15:22:24 服务已启动。重复运行此前的入口时，服务器发现启动标记，因而拒绝第二次启动。15:23:31 实时检查时控制器在等待接收器，尚无采集请求。使用本机 PowerShell 7 接入后，Windows 接收器和 SSH 子进程已按命令、创建时间和 CPU 亲和性匹配，[握手](handshake-verified.json)仅包含 selected 流、队列 16 MiB。

15:24:54 向同一服务提交[唯一请求](capture-request-receipt.json)，15:24:55 启动采集。15:25:26 核实实际解码进程、Pin 辅助进程和资源守卫。固定输入及同一窗口来自 `timing-input-v1`，收尾以 Windows 完整传输和独立输入审计为准。[接入前后服务器记录](capture-live.json) · [故障原因和入口修正](../../docs/change-log/2026-11-03-qwen32b-timing-input-attach.md)

## 2026-11-03 北京时间 15:50 · 内存保护终止接收

Windows 启动接收器前有 8.71 GiB 可用物理内存，触发保护时为 8,409,874,432 字节，距 8 GiB 下限约差 172 MiB。接收器当时自身常驻内存约 20.9 MiB。它切断 SSH 后读到提前结束的数据流，记录了 0 帧、0 字节和 0 个分块。收尾程序按原启动身份结束服务器控制器，15:50:33 系统服务已退出。[内存快照](qwen32b-first-v1-transport-guard.json) · [接收回执](receiver-result.json) · [服务器退出回执](server-finish.json)

服务器采集阶段的 766 个资源样本中，进程 RSS 加 32 MiB 预留最高 4.21 GiB，交换用量均为零。15:53:41 独立复核两端，未发现本轮进程。原模型、唯一请求、启动标记和失败记录保留。六份新服务器证据已按两端 SHA 核对。缺少完整结束帧，因此本轮没有执行轨迹验收或时序回放。[文件摘要](capture-evidence-sha.json) · [独立核验](capture-closeout.json)
