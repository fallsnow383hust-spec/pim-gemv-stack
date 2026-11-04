# 在新 8 小时窗口内验证并使用服务内传输

用户要求获得真实 32B GEMV 指令和访存地址，作为抽象 PIM 时序重放的输入；本轮不要求 logits 数值认证，也不新增正式时序矩阵。11 月 4 日北京时间 09:32 用户确认“同意新开 8 小时，先排障再采集”。保守从该分钟起计，到 **17:32** 截止，准备、认证、等待、真实采集和验收均计入；仅允许一次真实采集，单次最多 6 小时。[本轮授权](../../reports/qwen32b-timing-input-v4/AUTHORIZATION.json)

此前 v3 的服务器传输桥由 SSH 单独启动，位于登录会话的 cgroup；解码和控制器位于系统服务。资源检查汇总两者，但服务的禁止交换约束只覆盖服务内进程。旧失败没有保存实际触发样本，因此无法追溯认定是哪一个进程发生了交换，不能把本次结构调整说成已证明的旧故障根因修复。v3 的失败、空轨迹和 once 均保留。

本次将原来的 FIFO 读取、gzip 和带摘要的分帧发送放入系统服务控制器的线程，队列仍最多 16 MiB。Windows 使用 SSH 的 TCP 转发连接服务的本机回环端口，服务器不再额外启动服务外的 Python 传输桥。连接要通过本轮随机令牌、服务 invocation 和控制器 PID 核验，只接受一个读取者；令牌文件不提交 Git。保持原有数据帧、选层与连续窗口；每块最多 128 MiB，历史保留数据与新 trace 合计仍小于 8 GiB。小链路测试的 2,349 字节也计入该总量。

服务器任务与 Windows 接收、审计均沿用用户已批准的无固定 RAM 配额，任务 RSS 只观察；没有恢复原来的 8 GiB 内存停机条件。服务的 memory.high/max 为 max，memory.swap.max 为 0，AS 128 GiB、CPU 2、整机可用内存至少 32 GiB，磁盘保留至少 32 GiB。仅对本轮系统服务施加约束，不改账号、其他项目、全局缓存或旧实验。

候选 Linux 代码的 8 项测试通过，覆盖完整分帧/摘要/解压、错误令牌、空闲阶段断线、拒绝第二个读取者和保留交换触发样本；Windows 的 12 项现有检查通过。第一次 Windows 测试因沙箱临时目录不可写报错，改用仓库内隔离临时目录后通过，未更改被测行为。真实 SSH 通道还完成了一次 262,144 字节测试数据的 Windows 接收：压缩后 2,349 字节，逐字节、SHA、EOF、结束回执及 SSH 正常退出均通过。这些是小数据链路测试，没有加载模型、没有真实 GEMV 轨迹，不能作为 32B 输入完整性或时序结果。[Linux 测试](../../reports/qwen32b-timing-input-v4/short-gate-unit.json) · [Windows 检查](../../reports/qwen32b-timing-input-v4/local-tests.json) · [真实 SSH 小传输](../../reports/qwen32b-timing-input-v4/short-gate-ssh.json)

已部署至独立目录 `qwen32b-timing-input-v4`，11 份小文件两端 SHA 一致，服务器预检通过，旧服务和旧任务进程均已退出。模型复用已经验收的官方 Qwen2.5-32B-Instruct revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd` BF16，65,535,969,216 字节，SHA256 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`；只核对既有验收回执和 inode/大小，没有重新读取模型做摘要。采集 binary、pintool、prompt/teacher 输入均使用冻结版本。源码与部署摘要、服务参数见[部署回执](../../reports/qwen32b-timing-input-v4/deployment-check.json)。未改变 Oracle、页表布局、地址模型、预热/测量窗口或性能基线。

09:48 无交互启动被服务器 sudo 要求本人认证而拒绝，服务未启动、没有 once 或采集请求。已打开交互窗口；第一次窗口退出后，按用户“再打开一次”的要求核对无残留，于 09:50 重新打开。后续以本轮报告和实时身份回执为准，不能把这次认证等待称为采集已开始。[本轮报告](../../reports/qwen32b-timing-input-v4/REPORT.md)

09:50:11 追加：用户完成交互认证，唯一采集已启动，InvocationID `73f43b3bb5634308988a78056e37a4f3`。09:52–09:53 已独立核对实际服务器命令、start_ticks、PGID/SID、cgroup/线程 CPU 亲和性及 Windows 完整命令、CreationDate/StartTime ticks。服务器无固定任务 RAM 配额，交换为 0，可用内存 56.34 GiB，任务 RSS 2.51 GiB；没有服务外 Python 传输桥。当前在首个采集标记之前，尚无轨迹帧；不是输入验收通过。[真实启动现场](../../reports/qwen32b-timing-input-v4/capture-live.json) · [接收身份](../../reports/qwen32b-timing-input-v4/windows-live.json)

待办：完整接收与正常退出后执行独立结构审计，再报告是否获得可重放输入。空轨迹、断流或任何本轮失败均保留，不重采求通过。小模型筛选保持通过、严格数值失败的旧结论仍保留；不得扩展为 32B 全 CPU 清单已独立全流验证。单次采集最多到 15:50:11，整个窗口仍到 17:32，不重置。

09:58 同步补记：本地源码、测试和启动证据提交为 `c9451f3e4ed6cd03d59528eebf7815f90f7e4d60`，分支 `codex/pim-vecmat-20261028`。本轮多次远端读取因连接重置或 GitHub 443 不可达失败，未获得远端祖先核验，未进行推送；本地已保存、GitHub 未同步。诊断提交 `1ba4815c` 亦在待同步链中。后续以本轮 publication.json、当前 HEAD 和独立 ls-remote 结果为准。

10:09 同步恢复：远端 `8eeb412b30124af272800794911047cbccd665d9` 与本地祖先关系通过，普通推送后独立 ls-remote 精确核验 `d327683f3b1dbd17013bf3a0ebf64b2721fc40ca`，包含 `1ba4815c`、`c9451f3e` 及接续记录。10:08 现场仍为原身份采集，无交换或新失败，尚无 marker；没有重复启动。[本次同步证据](../../reports/qwen32b-timing-input-v4/publication-20261104-0209.json)

10:48–10:49 阶段推进：原进程已进入真实采集窗口及第 0 个预热 decode，首次观察到 `ROI_BEGIN`、`DECODE_BEGIN` 和 PIM GEMV 标记；限量读取本轮正在写入的 176,267 字节小 marker 文件，完整行中有 425 个 GEMV begin、424 个 end。只作为活跃阶段证据，不以未闭合的中间计数作验收，也未读取旧模型/trace。两端实际身份不变，无交换或故障；服务任务 RSS 39.16 GiB、整机可用 57.40 GiB，固定任务 RAM 上限仍未启用。Windows 当时只有 10 字节 gzip 头，尚未收齐输入。继续原唯一采集和后续独立验收。[阶段原始证据](../../reports/qwen32b-timing-input-v4/first-markers-observed.json)

10:53 接收推进：原 Windows 接收器累计收到 838,350,871 字节压缩数据，已封存 6 个 128 MiB 块，仍在接收。服务端实际身份、CPU 2、系统 cgroup 与原回执一致，memory.high/max=max、交换为 0，无失败；任务 RSS 51.04 GiB、整机可用 57.77 GiB。只更新阶段及资源证据，未改变代码/模型/窗口或重新启动进程；尚无 EOF、完整性验收或性能结论。[当前检查点](../../reports/qwen32b-timing-input-v4/CHECKPOINT.json)

10:56 日志同步：已核验远端祖先，普通推送阶段日志与小证据后，独立 ls-remote 精确匹配 `871c4b9cf2e79a6c1b4f25b2bd34580ac58a72c0`；分支 `codex/pim-vecmat-20261028`，CHANGELOG 其他任务 8 行仍未提交。[同步回执](../../reports/qwen32b-timing-input-v4/publication-20261104-0258.json)
