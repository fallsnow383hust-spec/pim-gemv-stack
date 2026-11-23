# 32B 连续 64 层完成与 72B 采集终止核验

2026-11-23 19:15:50（北京时间）复核实验服务器，为用户核对最新正式结果、配置和 PTW 执行路径。连续 64 层现有的 6 份测量均已验收。72B 的正式计时为 0/35，采集及计时进程已退出。此次新增记录来自原运行产物的核对。[小型结果和失败回执](../../reports/mmu-results-20261123/live-verified.json)

## 连续 64 层的三个匹配对

两种配置都连续测量同一第 2 个 decode token，包含 64 层、入口和输出头。每项测量 528,973,311 条指令，其中 31,234,560 条 PIM。每对使用同一提交输入摘要、物理映射、测量区间、预热和 PIM 配置。基线的 DTLB/STLB MSHR 为 8/16，对照为 1088/1088 加末级释放。两侧共有四级页表、4 KiB 页、四组 PIM、ITLB MSHR 4、4 个 walker、4 项 pending 和原有 `memory_slots=4` 行门限。[连续输入合同与配置](2026-11-17-qwen32b-full-decode.md) · [执行及验收代码](../../experiments/pim-four-compute-full64-20261116/full64_replay.py)

| 前一个 token 的预热范围 | 预热指令 | 8/16 基线周期 | 扩 MSHR＋末级释放周期 | 加速比 |
| --- | ---: | ---: | ---: | ---: |
| 完整 token | 535,355,594 | 1,219,842,112 | 1,148,362,182 | 1.062245× |
| 最后一层 | 18,562,824 | 1,219,946,393 | 1,148,446,191 | 1.062258× |
| 最后四层 | 42,845,937 | 1,219,852,694 | 1,148,370,403 | 1.062247× |

最后一项于 11 月 18 日 21:21:08 通过。核对六份原始 `output.json` 的 SHA-256 与验收回执，复验退出码、测量指令和 PIM 工作量、资源配置、PTE 及请求收发守恒和排空。读取旧版结果时先按原格式定位 `summary`，walker 等待统计从 `leaf_wait` 读取。模拟器 SHA-256 为 `a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85`，流水线 SHA-256 为 `a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3`。两套 MMU 配置、各对输入、物理布局及原始结果的摘要见回执。更新此前仅首对验收的 2/6 进度记录。[原首对核验](2026-11-18-ptw-capacity-complete-and-full64.md)

## 32B 七窗的有限容量压缩和容量 Oracle

以 11 月 18 日去掉独立 PTE 行门限后的同一 8/16 基线作分母。新基线与 Oracle 为 49/49，压缩补测为 14/14，服务器结果目录的计数对应归档。七窗按第 1、11、32、53、64 层、输出头及入口统计。仅压缩 1.002671×，仅释放 1.045349×，组合 1.081618×，组合相对仅释放 1.034696×。组合使用实际有限 8/16 条目。1088/1088 扩容加释放另得 1.103513×，属于容量 Oracle。七窗是分层加权估计，全层表对应旧四行门限下的连续 token 测量。[有限容量结果](../../reports/champsim-l1-group-20261118/RESULTS.md) · [49 项结果](https://github.com/fallsnow383hust-spec/pim-gemv-stack/blob/b54d7d82d3149403291cc806013d5058ead03a1f/reports/champsim-pte-downstream-20261118/RESULTS.md)

组合的 ITLB/DTLB/STLB MSHR 为 4/8/16，页表为四级，按 4 KiB 翻译。STLB miss 先预留 MSHR，再进四项 pending。walker 取请求后查共享 PWC。最深 PWC 自然命中且末级读被接受或并入在途的同一物理行时，释放 walker。原在途行关联用 PTE 行地址和 `(操作ID, PTE物理地址)` 回到每个翻译。完成回填后回收原 MSHR。四路 PIM 和 CPU 发起的页表读取经过共享计时缓存及 DRAM。模型同时对 walk 启动、PTE 发起机会和 walk 回填各限制为 1 项每周期。[配置](../../reports/champsim-l1-group-20261118/configs/compression-release.cfg) · [实现](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc)

## 72B 批次

11 月 18 日 22:10:31 的 Pin 日志报告 `native PIM padded matrix column is not readable`，流式回传记录 `Broken pipe`。采集在 22:10:34 以 `archive receiver failed` 结束，计时在 22:10:40 以 `capture failed` 结束。原来的 `capturing` 文件是停止前的心跳。检查时未发现相关进程、完整采集验收回执或正式计时产物。计划配置仍是 7 窗 × 5 档、256 GiB 模拟 DRAM。之前通过的短 trace 单独作为通路验收。[72B 批次与短测口径](2026-11-17-mshr-ptw-capacity-oracle.md)

本次只读核验服务器，复算已完成的六次正式测量。新增仿真次数为 0。
