# 2026-11-17　四路 32B 采样作业的主机停跑线降为 16 GiB

用户允许在 16 GiB 或 8 GiB 时停跑，本次对 `pim-four-compute-strata-20261116-v1.service` 采用 16 GiB。守卫每约 0.5 秒采样整机 `/proc/meminfo` 的 `MemAvailable`。低于 17,179,869,184 字节时中止当前窗口并按原规则重新排队，等于阈值时继续。新窗口仍需另有 17 GiB 的启动预算，入场门槛随停跑线从 49 GiB 调整为 33 GiB。单核、20 GiB cgroup 上限和作业 swap 为零的约束继续执行。[运行时检查](../../experiments/champsim-tlb-oracles-20261116/ram_workspace.py) · [本批入场和重试逻辑](../../experiments/pim-four-compute-full64-20261116/strata_campaign.py)

## 切换与验证

1 层预热的七个窗口已全部通过。在逐项核对输出 SHA256 后，09:51:49 停止原守卫，保留第 1 层四层预热已运行的 2 分 58 秒的日志。该尝试仍在预热，未产生正式输出。新的守卫于 09:55:47 在原服务名和 CPU 6 上重新启动该窗口。旧 invocation 为 `fc7519e0ea844a4db851f892058d4b67`，新 invocation 为 `5baceb61e1ec41b7b6b03709369ea11c`。[切换前完整结果摘要](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/before.json) · [停止回执](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/stopped.json) · [原预热日志](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/previous-warm4-sim.log)

本地 14 项单元测试全部通过，服务器独立运行其中 5 项守卫与重试测试。另在服务器用短子进程和注入的内存读数执行实际守卫循环，验证了 24 GiB 和恰好 16 GiB 均继续，16 GiB 减 1 字节会触发保护，作业 swap 的单独检查也会触发。共享函数为其他调用者保留 32 GiB 默认值，本批显式传入 16 GiB。各窗口回执记录本次启动时的可用内存和实际使用的停跑线。[测试源码](../../experiments/pim-four-compute-full64-20261116/test_strata_recovery.py) · [新旧源文件 SHA256、服务器测试和部署回执](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/deployment.json)

09:56:30 现场记录显示，正式窗口 `layer-001-warm4` 的守卫采用 16 GiB，模拟器 CPU 计数为 4,308 ticks。到 09:58:01，该窗口内主机可用内存最低达到 23.82 GiB，同一 PID 和启动 ticks 的模拟器 CPU 计数已增长到 12,871，作业 swap 为零。[运行中的守卫](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/live.json) · [实际跌破旧阈值后的模拟器状态](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/live-after-dip.json)

## 一层预热七个窗口的正式结果

输出头于 09:48:51 验收，测量 10,462,237 条架构指令，包含 760,320 条 PIM，耗时 30,260,525 个模拟周期，完成 380,681 次 walk。七项原始输出已与切换前的摘要、stdout、输入、请求响应、最终排空和测量直方图逐项复核。按原合同对 token 入口、五个代表层和输出头加权，第二个 decode token 估计为 1,214,811,427 周期、15,981,276 次 walk，四组同时计算的估计周期占比为 57.59%。这是一层预热档的分层估计，另七个四层预热窗口用于比较预热长度的影响。[输出头原始结果](../../reports/pim-four-compute-full64-20261116/strata/head_tail-warm1/output.json) · [七窗原始回执](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/campaign.json) · [逐窗核验和加权结果](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/warm1-results.json)

变更仅涉及主机作业调度。模拟器源版本 `5ed34257cbeda4c08596b879fcecbef221284a14`、二进制 SHA256 `a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85`、32B 输入、物理布局及测量区间均沿用原合同。四级 4 KiB 页表，ITLB/DTLB/STLB MSHR 为 4/8/16，四个 PIM 计算组。已完成窗口的模拟周期可按原定义比较，主机用时另计入等待和重试。[采样权重和输入摘要](../../reports/pim-four-compute-full64-20261116/strata-contract.json) · [四路正式基线版本](2026-11-16-pim-four-compute-strata.md)
