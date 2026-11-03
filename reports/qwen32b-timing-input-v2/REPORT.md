# 32B 选中窗口轨迹写入 Windows

## 部署与准入

11 月 3 日北京时间 16:30，九份部署文件的两端 SHA256 一致，服务器预检通过。非交互启动返回 `sudo: interactive authentication is required`。当时系统服务处于 inactive，没有启动标记，也没有采集请求。上轮已确认两端退出，只留下 0 帧。新一轮沿用原截止时间 20:23。[部署回执](deployment-check.json) · [启动现场](start-observation.json) · [上轮收尾](../qwen32b-timing-input-v1/capture-closeout.json)

在 Windows PowerShell 中运行一次以下命令，在本机终端输入服务器的 sudo 密码并保持窗口打开。入口会检查系统服务、选中流的 FIFO、Windows 接收器和 SSH 进程身份，通过握手后提交唯一请求。若再次调用入口，它会先检查已有请求和接收回执。

```powershell
C:\pim_gemv\experiments\qwen32b-capture\start-timing-input-windows.cmd
```

## 容量与运行范围

预计本次压缩轨迹约 2.67 GiB。依据是 7B 实测和 32B 选中窗口的 tile 数量，这个数字尚待本轮实测。服务器只压缩并发送数据，Windows 逐帧写盘，每帧最多 128 KiB，每个磁盘分块最多 128 MiB。接收程序记录自身 RSS 和系统可用内存，两者均只作观察。本地磁盘保留 32 GiB。原有轨迹共 2,857,520,286 字节，距合计低于 8 GiB 的预算还有 5,732,414,306 字节。完整结束帧、分块摘要和独立输入审计决定数据能否用于时序回放。[容量估算](../qwen32b-capture-solution-20261102/PLAN.json) · [本轮授权](AUTHORIZATION.json)

复用官方 Qwen2.5-32B-Instruct revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd` 的 BF16 GGUF，已验收 SHA256 为 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`。沿用 55 个提示 token、1 个预热和 1 个测量 token，第 1/11/32/53/64 层及 entry、head/tail 的既有连续窗口。使用原捕获二进制、Pin 工具、布局、CPU 2 及服务器资源限制。Windows 的 RAM 策略只适用于此次接收。结构审计独立执行，数值参考和正式周期矩阵均不在本轮范围内。[冻结方案](../qwen32b-timing-input-v1/AUTHORIZATION.json)

## 接收器验证

12 项本地回归通过。用上次停机时的 8,409,874,432 字节系统可用内存模拟等待首帧，定时检查触发后，测试接收器仍能收完数据、验证 SHA 和结束帧，并写出正确的压缩分块。另验证磁盘余量和到期检查仍能拦截。此验证使用小型构造数据，真实 32B 输入是否完整须以新回执为准。

## 16:53 · 真实采集启动

服务器在北京时间 16:53:34.766 启动了实际解码。16:55:34 独立核对了唯一请求、实参、CPU 2、控制器、解码进程、Pin 辅助进程及传输桥，并比对了 Windows 接收器和 SSH 的完整命令及启动时间。两端对应同一次运行 `1ba45b0046f14a008dd650c779470ccf`。服务器当时 RSS 含 32 MiB 预留为 2.30 GiB，未使用交换空间。Windows 已完成选中流握手，当时 0 帧、0 字节、0 个磁盘分块。前台程序将在收齐后校验分块和实验窗口，并将结果写入本目录。[独立核对](capture-live.json) · [接收握手](handshake-verified.json) · [唯一请求](capture-request-receipt.json)

## 17:18 · 服务器内存保护终止本轮采集

北京时间 17:18:56.005，实际解码运行 25 分 21 秒后，控制器以 `RSS plus transport reserve` 结束采集。这个检查要求解码、Pin 辅助进程、控制器、传输桥的常驻内存之和再加 32 MiB 后严格低于 8 GiB。760 个成功的定期样本中，最后一次为 8,578,138,112 字节，约 7.99 GiB。另存的故障快照中，解码进程占约 7.92 GiB，主机仍有约 54.17 GiB 可用，交换用量及内核 OOM 计数均为零。故障快照只列服务组内进程，缺少外部传输桥，无法据此还原触发瞬间的精确总量。[故障现场](qwen32b-capture/failure.json) · [最后一次成功的资源采样](model-stage-resource-current.json)

Windows 正常收到了传输结束帧。磁盘上唯一的 gzip 分块共 20 字节，独立校验了摘要并解压为 0 字节。服务器的边界日志为空，清单记录 0 条 CPU 指令、0 条 PIM 指令。此次单次采集没有产生可重放输入，未执行结构审计或时序回放。北京时间 18:48 再次核对了八份服务器新证据与本地副本的 SHA，以及两端实际进程，确认本轮均已退出。[传输回执](receiver-result.json) · [采集清单](qwen32b-first-v1/inventory.json) · [收尾核验](capture-closeout.json) · [退出与文件摘要](exit-verification.json)

代码检查发现，之前通过的 CPU 参考会在运行前请求系统回收这个模型文件的缓存页，并记录权重映射页和匿名内存。这次专用采集路径跳过了这两步。后续可把它们接入采集路径，并在内存保护触发时保存含传输桥的同一次快照。本轮没有该内存分类数据，尚不能确定哪类内存增长导致超限，也没有实测这一改动的效果。[控制器源码](../../experiments/qwen32b-capture/reference_round2.py) · [CPU 参考的实测记录](../qwen32b-rss-20261103/REPORT.md)
