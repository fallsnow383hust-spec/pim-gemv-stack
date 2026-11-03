# 32B CPU 参考与首条采样的新 8 小时窗口

用户确认“同意新开 8 小时”。按确认所在分钟起点保守计时，2026 年 11 月 3 日北京时间 12:23 开始，20:23 截止。等待管理员操作也计入。CPU 参考累计最多 2 小时，首条采样最多 6 小时。目标是在服务器任务 RSS 加 32 MiB 预留严格低于 8 GiB 的条件下完成参考，独立验收后采集一次。上一轮到期结论和全部失败现场保留。[新授权](../../reports/qwen32b-rss-20261103/AUTHORIZATION.json) · [历史失败的分析](2026-11-03-qwen32b-reference-memory-probe.md)

复用已验收的官方 BF16 模型，revision 为 `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，整模型 SHA256 为 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`。新服务核对旧接收回执的 SHA、文件身份（inode 17200158）、大小 65,535,969,216 字节、mtime、冻结输入 token 文件和参考/采集程序 SHA。原 771 张量验收可复用。新目录为服务器项目根下的 `qwen32b-rss-20261103-v1`，本地输出目录为 `reports/qwen32b-rss-20261103`。

独立预检通过。旧任务留存文件共 65,839,588,908 字节，预检时服务器剩余磁盘 40,163,246,080 字节。新服务保持 CPU 2、地址空间 128 GiB、cgroup high/max 6/7 GiB、零交换、宿主机可用内存至少 32 GiB。启动时仅针对经身份核验且当时无使用者的模型文件，向内核请求释放其已有的可回收缓存页；这是内核建议，效果由后续实测确定。原程序以相同输入执行，新增诊断线程与参考控制器在同一资源组。诊断线程每约 0.5 秒记录 GGUF 映射与其他映射的 RSS，以及匿名页等计数。独立的资源守卫继续检查原上限。[服务和启动检查](../../experiments/qwen32b-capture/reference_round2.py) · [部署及两端 SHA 回执](../../reports/qwen32b-rss-20261103/deployment-check.json)

12:28 核对时服务未启动，MainPID 为 0，新目录内没有参考进程的启动标记。服务器明确要求在交互终端认证。管理员只需在 Windows 终端运行 `C:\pim_gemv\experiments\qwen32b-capture\start-reference-round2.cmd`。指定服务以普通用户 xfy 运行。后续按服务和进程实际身份、资源与输出回执验收。[Windows 启动脚本](../../experiments/qwen32b-capture/start-reference-round2.cmd)

参考成功后先核验新 workload、routing、logits 的来源、形状、有限性、资源与冻结输入，再按请求合同发起一次采样。接收与验收入口为 `round2_capture_io.py receive` 和 `round2_capture_io.py audit`。接收仅选定窗口，8 GiB 轨迹限额计入原小模型轨迹 2,857,520,286 字节。已在本地用隔离的接收/审核替身核验参数与目录分派，新 bridge 两端 SHA256 相同，值为 `57282bf6547b07ddb251266c53993617c5a4b7ad581514da53399fdd3d910b7a`。当前尚无新 32B 参考、采样或数值结果。小模型的严格数值失败保留。[新轮接收与验收入口](../../experiments/qwen32b-capture/round2_capture_io.py)
