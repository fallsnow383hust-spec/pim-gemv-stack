# 2026-11-16　四级 ChampSim 的 TLB MSHR 容量 Oracle＋末级释放与全 L1 TLB 命中 Oracle

用户选择继续使用项目四级 Qwen2.5-32B `layer-001/warm1`，比较两个理想化条件。组合实验只放开 DTLB 和共享 STLB 的 MSHR，ITLB MSHR 固定 4 项。共同分母为 11 月 15 日的 8／16 持有版 **29,554,469 个程序周期**。同窗口的 8／16 释放版为 28,884,917 周期，16／32 释放版为 28,554,282 周期。固定相同输入、四级页布局、预热 19,027,196 条、测量 8,094,371 条，其中含 476,160 条 PIM 指令。[已验收的分母及两档释放对照](../../reports/champsim-leaf-wait-20261115/formal-results.json)

| 项目 | DTLB／STLB／ITLB MSHR | 有效映射的处理 |
|---|---|---|
| 容量 Oracle＋末级释放 | 1,088／1,088／4 | 两个数据路径容量各自等于翻译入口总上限。保留 miss、页表访问与合并。自然最深 PWC 命中、末级读被接受或合入在途行后，立即释放 walker。 |
| 全 L1 TLB 命中 Oracle | 8／16／4 | CPU 取指走 ITLB，CPU 数据与 PIM 矩阵、向量走 DTLB。仍仲裁各自的端口和等待正常命中延迟，真实标签未命中时按 ASID 从冻结映射取得 PA 和权限。有效映射均在 L1 完成。 |

两项使用相同的 4 个 walker、4 项 PTW pending、4 项在途 PTE 行、每周期 1 个 walk 发起和 1 个翻译回填。预取、邻域合并和其他 Oracle 均关闭。容量 Oracle 的验收要求全程及测量段两级 MSHR 容量阻塞均为 0，仍有真实 walk、PTE 读、交接和返回。全命中 Oracle 验收要求所有需求实际执行 L1 标签查找、有效命中、STLB 查询为 0、walk 为 0、PTE 行事务为 0。功能测试覆盖未映射 ASID、非规范地址和只读页写入，沿用原来的异常和权限规则。[两项实际配置及协议测试](../../experiments/champsim-tlb-oracles-20261116) · [命中路径](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc)

## 二进制、输入与门控

容量＋释放直接使用昨天的冻结二进制，SHA256 为 `958dc010b9c116b1099816041248e50f3d83734621c9ca4a6cc3da923d39270b`。全命中从同版源码增加缺省关闭的 `all_demand_l1_hit`，四级二进制 SHA256 为 `bcf4a0dc734a809ac3e25cef3abfcc21cf491fb19ef0295411ed646ca73e3115`。两项流水线 SHA256 为 `029af32e4263c208151722f506397748b53f08ab0e2f1473e4bbfd10bc549af7`。输入沿用已验收的 `b37d9ce9a0dcc418a977dbf198bee738eb6164fa8aec98f52b443c24f490d8aa`，启动前核对原文件设备、inode、大小和修改时间。两份 cfg 的 SHA256 分别为 `16dc6aac95d19d5791714b71db1f5daf0a393da5175355e99ae5bdb8a527197d` 和 `e05aae0fe733684787b121a2e48165bb3ca7f2a91eb7eac98d0964038f2c1521`。

同一真实 trace 小样本预热 512 条、测量 15,872 条。新二进制关闭 Oracle 的完整测量统计及物理布局与原控制相同，均为 62,289 周期。容量＋释放为 60,588 周期，仍完成 452 次 walk 和 447 次交接。全命中为 59,677 周期，3,108 次取指均命中，walk/PTE 行事务均为 0。新协议测试与原末级交接协议测试均通过。[构建哈希、小样本与协议回执](../../reports/champsim-tlb-oracles-20261116/gates.json)

## 执行与资源

服务器持久盘可用约 20.9 GiB，低于上一批 33 GiB 启动线。用户明确批准本批使用独立内存盘、只读原输入和程序，并按单通道依次执行。本批在 `/tmp/pim-tlb-oracles-20261116-v1` 的 tmpfs 写入，Linux Landlock 限制子进程仅能写本作业目录和 `/dev/null`，并验证对原控制器回执的只写打开被拒绝。正式项各自要求可用内存至少 50 GiB 启动，运行中留足 32 GiB，单核、零 swap、进程组内存上限 20 GiB。小样本与正式回执、原始输出分别取回本地。

正式服务的 invocation 为 `e94e08284e5b4260aaed8f73e6a61251`。首项于 09:49:07 启动，09:49:35 起的两次核查确认进程、启动标识及 cgroup 相同，CPU ticks 从 2,813 增至 3,012。[启动采样](../../reports/champsim-tlb-oracles-20261116/start.json) · [验收及正式入口](../../experiments/champsim-tlb-oracles-20261116/campaign.py)
