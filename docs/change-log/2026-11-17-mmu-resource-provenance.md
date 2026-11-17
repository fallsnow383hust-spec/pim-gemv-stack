# 2026-11-17　PTW 排队、PTE 在途槽和回填带宽的来源更正

用户要求明确 PTW pending queue 4 项、PTE 在途行记录 4 项，以及检查/回填 1 项每周期的机制和配置依据。本次逐项读取 Git 历史、Stage 2 原始说明、当前四级配置和实际处理代码。

## 来源核查

| 当前说法 | 最早可定位的项目来源 | 可确认的依据与范围 |
|---|---|---|
| PTW pending queue 4 项 | 2026-09-15 提交 c55b8c12014cd82f63231e14ac6b06af628b533b，Model finite PTW pending queue explicitly | 该提交在 configs/xeon6_mmu_baseline.json 增加 pending_queue_entries=4，并在 native/mmu/README.md 明确它是逻辑计时资源。此前已有活动 walker 的计量，该提交将未启动请求的排队容量单独建模。 |
| PTE 在途行 4 项 | 2026-09-13 提交 40c43dc17d0072c137f481c3851c7a24a28108f0，Implement stage 2 finite-resource MMU and reproducible acceptance gate | Stage 2 固定延迟 PTE 后端采用 memory_slots=4、每周期发出一个逻辑 PTE 请求，以及同物理行合并。该容量后来在接入计时缓存时继续限制 MMU 内部在途行。 |
| walk 结果回填 1/cycle | 同一 2026-09-13 提交 | fill_ports=1、walk_result_fills_per_cycle=1 是有限回填带宽设定。原说明将响应扇出作为理想化处理。当前“共享完成逻辑”是对 PTE 消费、FillWait、回填和通知流程的功能描述。PTE 检查端口及物理电路组织仍需单独设计。 |

原始 native/mmu/README.md 的表头为 Additional choice, beyond the original parameter table，PTE backend 与 Walk-result fill 列出了上述模型选择。9 月 15 日新增说明写明 PTW pending queue 为 logical timing resource。configs/xeon6_mmu_baseline.json 的 status 也明确属于建模参数。

本次找到的是项目内引入和沿用的证据。当前核查未找到将 pending=4、在途行=4、walk 回填=1/cycle 逐项推导到特定论文参数表、真实 Xeon 硬件规格或官方 ChampSim 配置的可核对来源。11 月 11 日采用用户给出的 CROSS 列更新数据侧 MSHR 时，范围为 DTLB/STLB 的 8/16，不能将该来源扩大到上述三个参数。

## 当前实现与更正

当前四级 configs/champsim_mmu_4level_itlb_8_16.cfg 中，ptw_queue_entries=4、memory_slots=4、fill_ports=1。该 cfg 的 SHA256 为 807a87d6aaebef9023ff7bc0baf3621926a5fea0ab150d52b5fd785a07c5da97。

在 experiments/champsim-itlb-4level-20261113/source/native/mmu/ 中，WalkWait 状态计数代表 pending queue 占用；memory_ 保存有限在途行及消费者关联；FillWait 通过 fill_ports 限制回填。一次 PTE 行返回可以在软件中处理多个消费者，PTE 描述符解析与等待者通知未独立计入检查端口和硬件时延。因此，把这些软件计时资源直接描述成已经确定数量和物理组织的三块硬件，超出了实现所提供的证据。

后续汇报须将它们标为项目研究 MMU 的容量/带宽假设，并将物理位置图标为待实现的硬件映射。排队、返回关联和检查回填的功能需求，不足以证明这里的具体容量和带宽取值。已有 8/16 及以上的性能结果继续表示各自冻结模型中的正式配对，不外推为真实硬件规格、官方原样 MMU 或已综合面积结论。

## 版本、验收与运行范围

发布基于 6727e8aaa09de06bba7aed30a2612ce80965a2d9，在独立分支 codex/mmu-resource-provenance-20261117 保存。本次只增加这份来源更正及 CHANGELOG.md 索引。验收为 Git 引入记录与当前 cfg 的逐字段交叉核对、来源路径核对及 Git diff 检查。正式实验新增 0 项、小样本新增 0 项。当前 cfg 的字节哈希与既有值一致，所有历史实验与失败证据按冻结合同保留。
