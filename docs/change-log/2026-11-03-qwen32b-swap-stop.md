# 32B 真实轨迹采集：解除 8 GiB 限额后触发交换空间检查

用户的目标是为抽象 PIM 时序重放记录真实指令和地址。沿用上一条记录的官方 Qwen2.5-32B-Instruct BF16 模型、冻结的 x86 程序与 Pin、55+1+1 输入及选中窗口；代码与部署版本为 `e3d1e31c8bae6b36d62ee87342a9c45c5953fd4d`。本条仅补充结果和证据，没有修改实验定义、资源配置、模型、布局或性能基线。[启动记录与版本](2026-11-03-qwen32b-server-ram.md) · [模型及二进制 SHA](../../reports/qwen32b-timing-input-v3/REPORT.md)

北京时间 19:09:31.187 启动，20:05:09.870 触发服务器禁止交换空间的检查，历时 55 分 38.683 秒。任务 RSS 加预留在 19:26:38 已超过 8 GiB，后续仍继续运行，成功样本中最高 15.57 GiB；失败现场整机可用 54.92 GiB，服务没有内存不足杀进程事件。守卫同时检查服务 cgroup 和含外部传输桥在内的进程。触发瞬间的样本未持久化，错误处理又只采了服务内进程，当时读数为零。没有证据把触发字节数归给某个进程。[原始故障](../../reports/qwen32b-timing-input-v3/qwen32b-capture/failure.json) · [资源时序与证据边界](../../reports/qwen32b-timing-input-v3/capture-closeout.json)

Windows 只收到 20 字节的空 gzip；核对 SHA 后解压为零字节，服务器也记录了零条 CPU、零条 PIM 和空边界日志。因此未得到可重放输入、周期或加速比，未进行结构审计。已独立核对两端无残留及八份本轮文件摘要，保留原始数据和失败现场。旧小模型筛选及数值结论与本轮分开。20:23 原截止已过，没有重启。下次应先验证能完整记录包含传输桥的触发快照，再判断哪一项需要修复。[完整报告](../../reports/qwen32b-timing-input-v3/REPORT.md) · [两端复核](../../reports/qwen32b-timing-input-v3/exit-verification.json)
