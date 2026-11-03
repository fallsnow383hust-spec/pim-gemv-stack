# 32B 采集在服务器达到任务内存限额，Windows 收到空轨迹

11 月 3 日的目标是把官方 Qwen2.5-32B-Instruct BF16 的选中窗口压缩并流式保存到 Windows，供指令与地址重放。实际使用原 55 个提示 token、1 个预热和 1 个测量 token，以及冻结的选层和窗口。模型 revision 为 `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，原模型 SHA256 为 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`。接收策略由 `ce1286ce` 部署，实际采集与两端进程见 `ba33a8a1`。[启动记录](2026-11-03-qwen32b-windows-trace-started.md)

16:53:34.766 启动，17:18:56.005 触发服务器 `RSS plus transport reserve` 检查，历时 25 分 21 秒。760 个成功资源样本的最大值为 7.99 GiB，接下来的一次检查触及 8 GiB。故障时解码进程约占 7.92 GiB，整机约有 54.17 GiB 可用，无 swap 或 OOM kill。精确触发值没有留存。Windows 接收了一个 20 字节的空 gzip，校验 SHA 后解压得到 0 字节。服务器清单及边界文件也显示零条记录。[故障和接收证据](../../reports/qwen32b-timing-input-v2/capture-closeout.json)

本轮一次实际采集已结束，未得到可回放轨迹、32B 周期或加速比。八份本轮服务器证据与本地 SHA 均相符，18:48 复核两端已退出。模型、原始故障回执和启动标记保留。已在报告中列出参考与采集两条路径的缓存处理和内存诊断差异，供下一次设计使用。[报告及后续排查方向](../../reports/qwen32b-timing-input-v2/REPORT.md) · [退出核验](../../reports/qwen32b-timing-input-v2/exit-verification.json)
