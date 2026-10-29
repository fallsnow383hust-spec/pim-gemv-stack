# 2026-10-29：Stage541完整1.7B Oracle参考完成三项

## 目标、范围与当前进展

继续用户已批准的统一整层采样校准：先获得完整执行参考，再判断选层样本能否估计周期、翻译计数和优化收益。本次是运行队列的验收记录，没有修改代码、硬件参数、选层策略、预热长度或资源上限，也没有启动新模型或重跑case。

19:43:24北京时间，1.7B完整STLB Oracle完成并由服务器控制器验收；同秒自动进入完整pc_role_stride对照。20:10现场正式完成3/120、等价gate完成2/2。1.7B整层样本和7B正式参考尚未开始，不能报告采样准确率或超大模型加速比。

## 来源、配置与校验

输入仍为Stage536的完整24层SmolLM2-1.7B原始混合trace，BF16权重、F32 KV、context256、单应用线程、1个预热token＋1个测量token。全流104,077,657条，测量退休50,839,817条，其中PIM 1,671,168条；PIM/CPU翻译请求55,391,232/13,429,301。采用full_pages和原列主序；2组、96周期计算、128B返回不变。只与本轮同模型、同ROI、同布局baseline配对。

- 模拟器SHA256：`a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe`。
- MMU配置SHA256：`2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`。
- 布局SHA256：`29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`。
- STLB result.json SHA256：`593e7d50b48ffe50f076e23b2b2724558694dd5b8c79767bcc609ec303a34c8c`。
- STLB output.json SHA256：`274ad3e64d4571eb25b12a1bffaf4eb476b30b085c6528a7591ce3857de69324`。
- STLB producer.json SHA256：`854012b767b37f5e5767d9bf8b54bb46c0318c285820cb98bcdfdd0bb467104d`。

本地收集器已独立重算并验收。本轮监测另对服务器10个已完成小文件与本地副本逐一核对SHA；未扫描、复制或重新hash历史trace/GGUF。输入配对继续采用已修复的冻结转换器/源stat/语义header/VM/范围/计数合同，原始整流SHA继续保留；这不等于独立指令体hash。之前的collector误报证据不删除。

第二路只读审计从原始output重新执行守恒检查并复算，三案各8个归档小文件的SHA/字节数均与mirror清单一致；STLB计算服务160,432,128周期和结果返回213,909,504B分别等于PIM指令数×96和×128。独立复核新STLB的576条资源采样：MemAvailable最低42.152GiB、RSS加RAM最高0.8921GiB、RAM目录最高6.715MiB、进程swap=0。三案合计检查1,770条资源采样。审计初次严格配置对比漏列预期的tlb_oracle_normal_lookup差异而误报；明确只允许此项及对应Oracle开关后全部通过，没有实验失败或文件修改。

## 完整参考结果与解释

| 配置 | 周期 | IPC | 相对本轮baseline周期减少 | speedup |
|---|---:|---:|---:|---:|
| baseline | 170,047,991 | 0.29897335 | — | 1.00000000 |
| PIM L1 Oracle | 157,901,727 | 0.32197125 | 7.14284475% | 1.07692293 |
| PIM STLB Oracle | 158,982,772 | 0.31978193 | 6.50711539% | 1.06960011 |

周期减少为`1 - case_cycles / baseline_cycles`，加速比为`baseline_cycles / case_cycles`，IPC为同次测量退休指令数/周期。三项周期均与Stage539同条件参考一致，只用于回归核验；本轮收益未借用旧baseline。

baseline的独立PIM walk为835,681次，walk周期总和52,857,249，平均63.25050946周期；STLB Oracle独立PIM walk为0，平均延迟应为null，不能写成0周期。STLB Oracle有效STLB miss为0，但自然标签miss仍为31,798,544，表示Oracle强制命中之前的标签观察值，不是31,798,544次实际walk。该配置还有2,947,380个合并等待者，walk路径合并为0，不能将所有合并等待都解释为等待页表遍历。MPKI分母仍是所有50,839,817条退休指令。

## 进程与资源

20:10:15现场核验控制器PID2354267、当前producer PID2368412、simulator PID2368413的完整命令、启动ticks、PGID/SID与各自启动记录一致。生产者连续进展至第50,000,001条扫描记录；模拟器进度日志也前进。STLB旧producer PID2356641、simulator PID2356642均已不存在；成功结果还记录两个子进程returncode为0、已回收。

Windows收集助手PID32728的完整命令和UTC启动时间`2026-10-29T11:03:27.1377257Z`与collector-launch-v2.json一致。未并发运行collect_once，未启动第二个助手或控制器。

现场任务RSS951,013,376B、RAM工作目录7,604,845B，系统MemAvailable46,556,745,728B，进程swap均0，满足8GiB/512MiB/32GiB边界。磁盘空闲121,436,172,288B只作观察；本轮新增服务器文件限于RAM，未降低旧磁盘线、删除数据或修改系统设置。新case的576条资源采样保留在本地；原始结果和监测快照见reports/stage541-layer-sampling。

## 边界、待办与同步

这里的“完整”指完整层数及既定1+1 decode窗口，不代表长上下文或稳态。完整步长预取对照、112项样本、7B完整参考仍由既有队列自动接续。七单元未齐全前不加权；不修改预热或选层追求通过。PIM数据/PTE共享争用抽象及其他已有局限保持不变。

本地REPORT与检查点已更新；本次日志、STLB小型证据和现场快照按授权进行普通Git提交与推送。只提交本任务内容，CHANGELOG中其他任务的未提交条目保留在工作区。同步是否成功以本次工具核验及后续回执为准，不提前宣称完成。

首次`git ls-remote`连接GitHub时返回`Recv failure: Connection was reset`，尚未获远端状态；本地证据已保存。保留该网络失败并进行普通重试，不能把连接失败误报成实验失败或已经同步。

本轮20个文件已提交为`fd2aedc`，分支`codex/pim-vecmat-20261028`。第二次普通远端检查仍失败：`Failed to connect to github.com port 443 after 21052 ms: Could not connect to server`。因此本轮**本地已保存、GitHub未同步**，未执行force push，也未更改远端或凭据；后续监测可在网络恢复后普通重试。服务器实验与本地收集助手运行不受此次GitHub连接失败影响。
