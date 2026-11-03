# 32B 的 Windows 接收器已接入真实采集

北京时间 16:53:34，管理员完成认证，受保护系统服务收到唯一请求并启动真实 Qwen2.5-32B-Instruct BF16 解码。沿用 `02184b9e` 冻结的输入与窗口，Windows 接收程序采用 `ce1286ce` 的流式落盘策略。此次核验复用已验收的模型 SHA256 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`，并将服务器的完整启动参数与冻结计划逐项比较。[范围与资源授权](../../reports/qwen32b-timing-input-v2/AUTHORIZATION.json)

16:55:34 现场核对了服务器进程的命令、启动 ticks、进程组、会话、CPU 和资源分组，也校验了 Windows 记录的命令、启动时间及 SSH 父子关系。两端使用同一服务调用标识，接收器完成握手，尚无数据帧。此次记录确认采集已启动。窗口完整性、真实压缩大小及可用于重放的输入要等传输结束并完成审计后才能确认。[报告](../../reports/qwen32b-timing-input-v2/REPORT.md) · [进程与传输现场](../../reports/qwen32b-timing-input-v2/capture-live.json)
