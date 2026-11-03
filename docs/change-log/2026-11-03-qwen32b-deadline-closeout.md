# 32B 输入准备与首条采样到期记录

原定 24 小时已于 2026 年 11 月 3 日北京时间 10:14:30.601063 到期。本轮模型输入准备完成，32B CPU 参考因服务器内存保护失败，首条采样未启动，32B 数值未验收。

本轮目标是为官方 Qwen2.5-32B-Instruct 准备 BF16 输入并采集首条样本。固定 revision 为 `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`。17 个官方分片验收通过，完整模型保留在服务器上，共 65,535,969,216 字节。两端整文件 SHA256 均为 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`，发送端校验了全部 771 个张量载荷。[模型与传输核验](../../reports/qwen32b-capture-20261102/resume1-reference-failure-evidence/verification.json)

09:28:59，CPU 参考运行约 31 秒后，参考进程和控制器的常驻内存加 32 MiB 传输预留达到 8.3077 GiB，超过严格小于 8 GiB 的服务器要求。参考程序没有生成 workload、routing 或 logits，因此首条采样没有可验收的参考结果。[失败快照与限额](2026-11-03-qwen32b-transfer-complete-reference-rss.md)

截止后于北京时间 10:14:31 复核，Windows 无本任务发送器或 SSH，服务器无本任务进程，接收服务已退出。两个一次性启动标记、整模型及原始失败记录均保留。服务器没有采样请求或首条采样目录。[到期现场回执](../../reports/qwen32b-capture-20261102/deadline-closeout-20261103.json)

小模型加载和筛选保持了既有输出与冻结窗口。严格 CPU/native 数值比较仍失败，最终一行有 3,630 / 49,152 个值超出既定容差。32B 没有首条采样、数值认证或正式时序结果。[小模型筛选验收](../../reports/qwen32b-capture-20261102/small-compatibility-preservation.json) · [小模型数值结果](../../reports/qwen32b-capture-20261102/small-independent-numeric.json)

到期结论保存后，已删除本轮自动监测 `32b`。
