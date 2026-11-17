# 2026-11-17　四路 32B 分层基线进度与内存保护后的接续

截至北京时间 09:36，14 个正式基线窗口中已有 6 个通过，输出头及收尾窗口正在重新运行，另有 7 个四层预热窗口待运行。用户要求采用能覆盖不同层的真实 32B trace，检查实际四路 PIM 并行以及预热长度对周期的影响。昨天预计约 01:10 完成，批次在前一晚中断，该估计已失效。[09:36 服务及模拟器现场](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/resume-running.json)

## 六个已完成窗口

以下均取第二个 decode token 的测量区间。每个代表层都完成了 476,160 条 PIM 指令。四路占比取实际有四组同时计算的周期数除以该窗口的全部测量周期。取指 walk 按发起遍历的首请求归属取指侧，ITLB miss 也可以在共享 STLB 命中或合并。[逐项验收及原始输出 SHA256](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/verified.json)

| 1 层预热窗口 | 测量周期 | 四组同时计算 | 全部 walk | ITLB miss | 取指发起的 walk |
|---|---:|---:|---:|---:|---:|
| [第 1 层](../../reports/pim-four-compute-full64-20261116/strata/layer-001-warm1/output.json) | 18,570,262 | 57.50% | 243,749 | 15 | 3 |
| [第 11 层](../../reports/pim-four-compute-full64-20261116/strata/layer-011-warm1/output.json) | 18,460,493 | 57.83% | 243,756 | 0 | 0 |
| [第 32 层](../../reports/pim-four-compute-full64-20261116/strata/layer-032-warm1/output.json) | 18,449,871 | 57.89% | 243,727 | 0 | 0 |
| [第 53 层](../../reports/pim-four-compute-full64-20261116/strata/layer-053-warm1/output.json) | 18,513,204 | 57.48% | 243,773 | 0 | 0 |
| [第 64 层](../../reports/pim-four-compute-full64-20261116/strata/layer-064-warm1/output.json) | 18,596,400 | 57.46% | 243,763 | 0 | 0 |
| [token 入口](../../reports/pim-four-compute-full64-20261116/strata/entry-warm1/output.json) | 1,949,805 | 0.00% | 463 | 319 | 58 |

六项均退出 0，每项的模拟器输出哈希、末行 stdout、原始归一化输入摘要、退休指令及 PIM 数、四路占用直方图、ITLB 和数据侧请求响应、PTE 完成数及最终队列排空均已在本地复核。入口的测量区间有 464,252 条 CPU 指令，PIM 指令数为 0。六个窗口共用布局 SHA256 `9e4f0b0ef2afcc13d343559cfd94adb92f93c65c9f86042052a5f29e756a0eca`，166 个取指页。[原控制器六项累计回执](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/campaign.json)

## 中断和恢复

11 月 16 日 20:58:31 开始 `head_tail-warm1`。21:11:44 内存保护终止管道，服务退出 1。原守卫在主机可用内存低于 32 GiB 或作业使用 swap 时中断。原服务的 swap 峰值为 0，cgroup 内存峰值为 15.87 GiB，上限为 20 GiB，据此定位为主机可用内存触线。最后一条周期采样在 21:11:41，记录的最低可用内存为 34.92 GiB，触发瞬间的精确读数未保存。输出头只留下进度日志，当时退休 9,999,618 条，未生成正式输出。原 `state.json` 仍写着 running，服务和 cgroup 已无模拟器。[失败现场](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/failure-inspection.json) · [异常栈](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/failure.json) · [中断时的模拟日志](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/sim.log)

11 月 17 日 09:32，主机可用内存为 52.21 GiB。核对六项结果摘要、原始输入就绪回执、二进制及配置后，归档了旧管道的部分输出和原控制脚本。09:32:29 从头重跑该输出头窗口。原 invocation 为 `57c768773d834c859141f04bc023b120`，新 invocation 为 `fc7519e0ea844a4db851f892058d4b67`。在两次现场读取中，同一模拟器的 CPU ticks 从 0 增至 14,567。作业维持单核配额、20 GiB 内存上限、0 swap，主机保留 32 GiB，每项在主机可用内存达到 49 GiB 时入场。[接续前校验](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/prepared.json) · [09:33 现场](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/resume-start.json) · [09:36 现场](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/resume-running.json)

控制器现在会校验已验收结果并跳过这些窗口。遇到主机内存保护时，保存本次部分输出和触发时的可用字节数，把中断窗口放回待跑队列，其余符合条件的窗口可先运行。其他异常写入失败状态并保留错误原因。修改范围为资源守卫和批次控制器，模拟器、MMU、trace、测量边界沿用同一版本。3 项恢复逻辑测试在服务器通过，本地包含原有输入测试共 12 项通过。[批次控制器](../../experiments/pim-four-compute-full64-20261116/strata_campaign.py) · [资源守卫](../../experiments/champsim-tlb-oracles-20261116/ram_workspace.py) · [恢复测试](../../experiments/pim-four-compute-full64-20261116/test_strata_recovery.py)

## 版本与后续判读

模拟器源版本 `5ed34257cbeda4c08596b879fcecbef221284a14`，二进制 SHA256 `a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85`。正式配置为四级 4 KiB 页、ITLB/DTLB/STLB MSHR 4/8/16、4 个 walker、4 项 PTW pending、每周期最多发起 1 次 walk，4 个 PIM 计算组共享 2 条返回通道。正常翻译 CPU 指令、CPU 数据与 PIM 地址。当前仅有基线，邻域合并、预取与 Oracle 均关闭。[原始配置、输入及版本摘要](2026-11-16-pim-four-compute-strata.md) · [部署前后脚本字节摘要](../../reports/pim-four-compute-full64-20261116/strata/recovery-20261117/prepared.json)

在同一实现、输入、布局和预热条件下比较基线与对应对照。同一档的七项齐全后按预定权重估算整个 token。两档测量同一窗口后计算预热敏感性。完整连续 64 层仍需另行采集，本批为真实窗口的分层采样。[窗口和权重](../../reports/pim-four-compute-full64-20261116/strata-contract.json) · [汇总程序](../../experiments/pim-four-compute-full64-20261116/summarize_strata.py)
