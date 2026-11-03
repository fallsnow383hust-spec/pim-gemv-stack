# 32B 抽象 PIM 时序输入采集在第一帧前终止

本轮目标是取得真实 Qwen2.5-32B-Instruct BF16 解码的 x86/PIM 指令、地址和依赖，作为后续 TLB 与页表遍历时序回放的输入。沿用官方 revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`、已验收的 GGUF SHA256 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132` 和 `02184b9e` 冻结的窗口及布局。实际运行使用 55 个提示 token、1 个预热和 1 个测量 token 的配置，已核对真实启动参数。一次性启动保护在先前重复调用时生效；随后通过 `202a53cc` 记录的原服务及同一请求启动采集。[启动现场与操作记录](2026-11-03-qwen32b-timing-input-attach.md)

采集于北京时间 15:24:55.344 启动。15:50:27.202，Windows 可用物理内存从准入时的 8.71 GiB 降到 7.83 GiB，低于接收器要求的 8 GiB。接收器自身 RSS 为 21,950,464 字节，此快照不能识别系统中其他内存的使用者。随后 SSH 结束，接收器记录缺少完整结束帧。所选流为 0 帧、0 字节、0 分块；服务器留下的空标记和零计数清单与此相符。[接收端快照](../../reports/qwen32b-timing-input-v1/qwen32b-first-v1-transport-guard.json) · [传输回执](../../reports/qwen32b-timing-input-v1/receiver-result.json)

控制器按完整命令、启动 ticks、进程组、CPU 和 cgroup 核对身份后停止。15:50:33 服务器确认服务退出，15:53:41 对两端做独立复核，未发现本轮进程。766 个服务器采集样本中 RSS 含预留最高 4.21 GiB，未记录交换或 OOM kill。复核了六份新证据的 SHA，包括保存在本地、未纳入 Git 的资源明细。原模型和启动标记保留。[收尾核验](../../reports/qwen32b-timing-input-v1/capture-closeout.json)

此次授权的一次实际采集已经使用。轨迹验收和时序回放均未开始，32B 的地址翻译开销、周期和加速比尚无结果。本轮按指令和地址验收，既往小模型的筛选保持通过、严格数值比对失败仍分别保留。Windows 入口在重复调用时会报告这次终止的内存和帧数。[本轮报告](../../reports/qwen32b-timing-input-v1/REPORT.md)
