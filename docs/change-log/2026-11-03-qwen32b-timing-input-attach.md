# 32B 真实采集接入已启动的服务

2026-11-03 北京时间 15:22:24，系统服务 `pim-qwen32b-timing-input-v1.service` 启动，并在等待 Windows 接收器前写下 `capture.once`。旧的 Windows 入口每次都调用服务器的启动预检，所以操作员重复运行时只看到 `AssertionError`。15:23:31 实时核对了服务器时间、系统服务和实际控制器，此时距 20:23 的截止时间还有近五小时，既没有采集请求，也没有接收桥或 Windows 接收器。服务启动标记和实际采集请求是两份独立的记录。

本机旧版 `powershell.exe` 的默认策略拒绝执行接入脚本。本次由已安装且允许执行本地脚本的 PowerShell 7 接入同一个控制器。接入前 Windows 有 8.71 GiB 可用物理内存。验证两端握手、CPU 2、进程命令与创建时间后，15:24:54 写入本轮唯一请求，15:24:55 启动实际采集。15:25:26 在系统服务的 cgroup 内查到 `stage513-decode` 和对应的 `pind`。解码程序沿用 Pin 启动进程的 PID、start_ticks、PGID 和 SID。实测启动参数逐项等于设计提交 `02184b9e` 中的采集参数。[接入前后现场](../../reports/qwen32b-timing-input-v1/capture-live.json) · [Windows 握手](../../reports/qwen32b-timing-input-v1/handshake-verified.json) · [唯一请求回执](../../reports/qwen32b-timing-input-v1/capture-request-receipt.json)

基于部署提交 `513936d7` 修正了 Windows 入口。同一命令会先查服务和请求。服务在等接收器时直接接入，已有请求时只显示状态，仅在无服务、无标记且仍在授权期时发起管理员启动。查询在截止后仍可用。七个离线场景验证了启动、接入、重复调用和拒绝条件；既有七项输入测试通过。收尾脚本还核查服务器干净退出的回执，并保留资源守卫的失败证据。

输入沿用已验收的官方 Qwen2.5-32B-Instruct BF16 模型和原定窗口。此处验收的是实际采集已经启动。完整轨迹要等结束帧、两端摘要、窗口和指令逐项审计；本次启动未产生 TLB 周期或加速比。[部署范围与模型版本](2026-11-03-qwen32b-timing-input-deployment.md) · [本轮实验报告](../../reports/qwen32b-timing-input-v1/REPORT.md)
