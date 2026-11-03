# Qwen2.5-32B CPU 参考和首条采样

本轮于 2026-11-03 北京时间 12:23 开始，20:23 截止。使用服务器已验收的官方 BF16 模型，沿用单线程 CPU、CPU 2、F32 KV、context 256、55 个提示 token 和两个指定的解码 token。管理员启动的系统服务运行编号为 `74871b99a9e3404793d31d4863264d0d`。[运行授权](AUTHORIZATION.json) · [现场身份](verified-live-1239.json)

## CPU 参考已通过

12:38:03 至 12:39:53，冻结的参考程序在 110.09 秒内完成。独立收回并核对 workload、routing 和 logits 的 SHA256。三行各 152,064 个 float32，全部 456,192 个数值均有限。三行独立求得的最大值索引为 4621、4621、4938，与程序输出一致。预热和测量分别覆盖冻结形状的 449 次 GEMV。原始 logits 保存于本地和服务器；其 SHA256 为 `78d05bfc4f17a0e1d8bb3b99d7788fbbfb2c56f4b82649b907aa5086c76a1a3c`。[独立验收](reference-acceptance.json) · [文件摘要](reference-evidence-sha.json) · [路由记录](qwen32b-reference/routing.json)

55 个定期资源样本中，任务 RSS 加 32 MiB 预留的最大观测值为 6,478,434,304 字节（6.03 GiB），低于 8 GiB 上限。有效映射样本 193 个，其中模型权重的最大常驻量为 6,236,962,816 字节（5.81 GiB）。服务器可用内存最低 54.56 GiB，交换用量和 OOM 计数均为零。另有一次诊断在参考进程退出时无法匹配身份，单独保留。上一轮曾触及 8.31 GiB；旧轮缺少映射明细，无法只凭两次运行断定缓存建议造成了全部差异。[内存明细](reference-memory.jsonl.gz) · [资源记录](model-stage-resources.jsonl.gz)

## 首条采样进行中

12:41:28 启动了唯一的 Windows 接收器，握手确认只接收 selected 流，队列上限 16 MiB。12:42:18 写入一次采样请求。现场核对了 Pin 的原始启动命令、执行后实际的采样程序、插桩进程、传输进程的命令与启动身份、CPU 绑定和资源组。原系统服务在 SSH 终端关闭后继续运行。[握手](handshake-verified.json) · [采样请求](capture-request-receipt.json) · [实际运行身份](capture-live.json)

尚待采样完成后，独立验收所选窗口、分块 SHA、CRC、EOF、132 个控制帧、898 次 GEMV、PIM 指令数、tile 覆盖及矩阵和向量清单，再比较最终一行 logits。当前的 CPU 参考通过只说明本轮基准输入与输出可用。小模型的严格 CPU/PIM 数值失败继续保留，32B 尚无采样完整性或数值结论。
