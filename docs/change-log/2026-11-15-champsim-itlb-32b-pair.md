# 2026-11-15　四级共享 STLB 的 32B 正式对照启动

按用户要求，在实验服务器运行 ChampSim 的 Qwen2.5-32B 原始 `layer-001/warm1`。本批只有两项，按顺序运行新基线和 neighborhood。两项共用独立 ITLB/DTLB、同一 STLB/PTW、四级页表、二进制、原始输入和流水线。两份 pipeline 配置逐字段比对，唯一开关是 `neighborhood.enabled`。加速比须取本批两份通过验收的测量周期。

| 正式范围 | 取值 |
|---|---|
| 原 trace 逻辑范围 | [516919283, 544040850)，另含原有 1 条 lookahead |
| 预热 / 测量 | 19,027,196 / 8,094,371 条指令，测量含 476,160 条 PIM |
| MMU | L1 ITLB/DTLB MSHR 为 4/8，共享 STLB MSHR 16、PTW pending 4、walker 4、1 walk/cycle |
| 运行保护 | 单通道、CPU 6、CPUQuota 100%、零 swap、每项 7,200 秒，地址空间上限 128 GiB |
| 启动 / 运行余量 | 启动内存至少 50 GiB、磁盘至少 33 GiB；运行中每 0.5 秒检查内存和磁盘 32 GiB 保留线 |

服务器使用 `6f0e3d256647f2826bb9b436e513988ebf8f5ae2` 的已验收源码，核对了 65 个 Git 文件和既有核心的 81 个源码哈希。服务器编译的新二进制 SHA256 为 `9faeaa67a01f93e75106c2db65bdc2c823a8690fc76cefb03109fad783d20e68`。新配置 SHA256 为 `807a87d6aaebef9023ff7bc0baf3621926a5fea0ab150d52b5fd785a07c5da97`，复用原派生输入的压缩 SHA256 `b37d9ce9a0dcc418a977dbf198bee738eb6164fa8aec98f52b443c24f490d8aa`。构建首版的 Windows 归档导出把 cfg 的 LF 改为 CRLF，哈希检查在编译前拒收。保留 v1 原始失败记录，以原始 Git 字节另建 v2。

服务器通过既有前端门控和实际 trace 小样本。关闭/开启分别退休 16,384 条指令，均收到 3,296 笔取指翻译并正常排空；布局哈希相同，邻域更新为 0 / 343。正式验收另外检查工作量、I/D/PTE 请求与完成数、各队列排空、实际配置和两项新布局的哈希。

为达到内存启动线，将本项目此前移入内存盘的 1,642 个 gem5 编译对象（4.28 GiB）、3 个旧构建副本（2.61 GiB）和 1 个独立调试副本（0.94 GiB）恢复到持久磁盘。逐文件校验 SHA256 并保留旧路径，具体变更、恢复路径与资源回执见服务器运行目录。原 trace、模型权重、旧性能结果均保留。

11:16:52（北京时间）正式 baseline 获准，实测启动余量为内存 50.61 GiB、磁盘 33.78 GiB。单元 `pim-itlb32b-formal-20261115-v2.service` 的 invocation 为 `925ee4d3f9a1400aa39ee81322781b91`。11:17:46 和 11:17:49 两次检查均匹配同一可执行文件、start_ticks 和 cgroup，CPU ticks 从 5,427 增至 5,729，服务 swap 为零。此时 baseline 正在读取正式输入，开启版等待基线通过，正式性能结果为 0 项。

11:21:35 复核，模拟器已完成代码页预扫描并向 O3 送入首批 8 条指令，测量标志为 false，处于预热。此时峰值 RSS 为 15.08 GiB，已采样的最低主机可用内存 35.56 GiB、磁盘 33.78 GiB，swap 为 0。[预热现场回执](../../reports/champsim-itlb-32b-20261115/progress-check.json)

服务器运行目录为 `~/projects/pim-gemv-stack-stage512-20260927/itlb32b-pair-20261115-v2`。后续从 `formal-state.json`、`formal-result.json`、各 case 的输出和当前进程身份核实进度。本批完成后只与同批新基线配对，11 月 11 日数据侧 1.008912× 结果继续保留原口径。[启动与门控回执](../../reports/champsim-itlb-32b-20261115/server-startup.json) · [独立现场采样](../../reports/champsim-itlb-32b-20261115/launch-check.json) · [运行与验收程序](../../experiments/champsim-itlb-32b-20261115/formal.py)
