# 取消遗漏的服务器任务内存配额，实际启动 32B 采集

用户要采集真实解码产生的指令与访存地址，保存在 Windows，供抽象 PIM 时序重放。前轮仅取消了 Windows 接收器的内存限制，遗漏服务器端的 8 GiB 任务 RSS 停机条件和系统服务的 6/7 GiB 配额，导致 25 分 21 秒后中止、零条轨迹。本次按用户更正，在独立 v3 服务中去掉这三项；共享服务器必须保留 32 GiB 可用内存，原截止仍是北京时间 20:23。既有失败、模型与采集定义保留。[前轮故障](2026-11-03-qwen32b-windows-trace-server-rss.md) · [本轮授权](../../reports/qwen32b-timing-input-v3/AUTHORIZATION.json)

修改涵盖守卫、服务创建、两端握手、Windows 接收及结束后的独立审计；未改模型、二进制、指令或地址生成方法、窗口、页布局或硬件。复用已验收的官方 32B BF16 模型；九份部署文件的两端摘要一致，Windows 的 12 项测试与 Linux 的守卫回归通过。Linux 的 12 GiB 占用为模拟样本。本轮实际运行信息和模型、二进制及 Pin 的完整 SHA 见[实验报告](../../reports/qwen32b-timing-input-v3/REPORT.md)与[部署回执](../../reports/qwen32b-timing-input-v3/deployment-check.json)。

19:09:30 发出唯一请求，19:09:31 真实解码启动。19:12:48 核对了 Linux 控制器、解码、Pin、传输桥及 Windows 接收器、SSH 的身份，以及服务和上级 cgroup 无固定内存配额。当时任务 RSS 加预留约 1.97 GiB，整机约有 54.47 GiB 可用；选中流已握手，尚未收到首帧。要得到可重放输入，还需要完整结束帧、两端证据及独立结构审计；当前没有周期或加速比。[唯一请求](../../reports/qwen32b-timing-input-v3/capture-request-receipt.json) · [两端实测](../../reports/qwen32b-timing-input-v3/capture-live.json)
