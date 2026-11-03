# 32B 首条采样因 Windows 接收端内存不足而终止

本轮目标是复用已验收的官方 Qwen2.5-32B-Instruct BF16 模型，在原服务器资源限制下完成 CPU 参考和一次所选窗口采样。模型 revision 为 `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，GGUF 包含 771 个张量，SHA256 为 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`。采样程序 SHA256 为 `a120c9b22f096770f1e1814b47faff17eb1e55d1bf6708e954ad5a0915c7adb1`。CPU 参考用时 110.09 秒，456,192 个输出均有限，已独立验收。[运行授权](../../reports/qwen32b-rss-20261103/AUTHORIZATION.json) · [参考验收](../../reports/qwen32b-rss-20261103/reference-acceptance.json)

北京时间 12:42:18 发出唯一采样请求。13:30:10，接收器因 Windows 可用物理内存低于 8 GiB 结束 SSH 子进程。此时已收到握手，所选数据流累计 0 帧、0 字节，无分块或完整结束标记。守卫未记录触发瞬间的精确内存余量。服务器采样阶段 1,504 个资源样本中，任务 RSS 含预留最高 6.07 GiB。此前 6.5/6 GiB 授权仅用于模型上传程序。[采样请求](../../reports/qwen32b-rss-20261103/capture-request-receipt.json) · [接收回执](../../reports/qwen32b-rss-20261103/capture-failure-evidence/receiver-result.json) · [内存守卫](../../reports/qwen32b-rss-20261103/capture-failure-evidence/receiver-guard.json)

保留现场后，通过完整命令、启动时间、进程组、会话、CPU 绑定及 cgroup 核对服务进程，以 pidfd 准确终止采样进程。服务器返回码 −15 对应这次主动收尾。两端均无本任务进程残留。保存并逐项核对了 10 份服务器小文件的 SHA256，含资源记录、失败回执、标记及清单。首条输入未取得，无法执行 SHA/CRC/EOF、窗口、tile 和最终行数值验收。本轮以采样失败收尾，没有重采或运行正式时序矩阵。小模型已通过的筛选保持与已失败的严格数值对比均沿用原记录。[完整报告和退出证据](../../reports/qwen32b-rss-20261103/REPORT.md) · [证据校验表](../../reports/qwen32b-rss-20261103/capture-failure-evidence/verification.json)
