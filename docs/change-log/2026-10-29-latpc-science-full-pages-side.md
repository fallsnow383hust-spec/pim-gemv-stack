# 2026-10-29 LATPC负载核对与独立科学full_pages队列

## 用户目标与范围

用户要求整理大模型/科学计算workload、采样与选择依据，将参考论文更正为LATPC，并明确选择“PIM模拟：按新完整页面翻译模型跑baseline／Oracle／预取器”。在侧对话单独实施，不承接旧夜间任务，不修改主Stage541或Virtuoso任务。源码/报告单独目录，Git记录使用独立分支，避免改变主工作区分支或暂存无关改动。

## 核查及变更

阅读当前CHANGELOG、Stage541方案/检查点、Stage539完整回放、Stage517科学驱动与Xeon科学报告；核对LATPC本地原文第9页/印刷426页表3和实验设置。确认ATAX/BiCG/GESUMMV/MVT为规则高L2-TLB-MPKI组。前三种有数值验收过的本项目适配，MVT未实现。本轮没有实现LATPC机制；预取器为既有pc_role_stride。

服务器既有四负载pilot和capture仍存在，精确CPU访存宽度、原PIM操作数、GEMV边界、完整8+32科学迭代及旧捕获数值验收可复用。只读文件头/小sidecar，复用原SHA，不重新扫描/hash大trace。主Stage541于19:20现场核验仍运行：2项gate、2/120正式通过，STLB参考运行中。

新增experiments/latpc-science-full-pages-20261029：有限单回放队列、资源守卫、完整页面计数验收、独立导出重算。先4个1+1 gate，再4尺寸×4配置共16项正式8+32回放；同负载baseline生成布局，其余三项读取相同布局。所有旧输入与模拟器只读。新baseline不能与旧expanded/matrix_base或旧固定延迟结果混算。

冻结Stage537二进制SHA256 97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739；MMU 2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2。baseline模板426890ba593034619e2d5d6f14167ba3bda2ff5ee76ccb56fa25f6677a887ce3；计数验收器逐字节复用Stage541，f18a7280d14f1476847412dc995c14c48c83f7793154decee336c0c55cb51eaa。修正后的控制器5fc2d3890f2f1d1ac4208e4a772c355fef57f8d469d34587c22e839925690f47。完整代码/配置/输入契约/输出哈希见本轮证据。

## 失败与修正

首次沙箱SSH读连接被拒绝；为用户明确要求的服务器实验，通过正常审批核查后成功，没有绕过审批。第一次控制器launch命令行读取发生启动竞态，字段为空；后续按完整命令、启动ticks、PGID/SID核验，不据旧PID重启。

19:26首项ATAX短回放正常退出（returncode=0），全部通用计数验收已通过，新增whole-run检查误用pim_instructions，真实字段为pim_issued，导致导出检查KeyError后队列停止。已下载并独立验证同一原始输出：全程PIM24576、测量PIM12288、测量指令232290、测量周期654989。保留initial源码/state/launch/log与result-initial-failed.json；只修复结果检查，复用原输出，无模拟重跑。确认旧控制器及模拟器退出后启动接续控制器，首次已完成case由既有输出重验，后续case正常执行。

没有失败正式case进入统计，没有为正收益改输入、硬件、配置或窗口。

## 资源与验证

独立RAM目录/dev/shm/pim-latpc-science-20261029-v1；CPU4、单回放，避开主CPU2/6及SMT同核。科学RSS+RAM<2GiB，与Stage541合计<8GiB，系统MemAvailable≥32GiB、进程swap=0、进程地址空间4GiB、RAM小文件<128MiB。服务器持久新增0，不降低旧磁盘保留线，不下载权重或生成大trace。短gate15分钟、完整case2小时、有限队列36小时；故障仅停止本任务，保留证据。

本地脚本语法检查通过；首项真实输出已独立重算；其余入口gate与正式结果按CHECKPOINT.json、collection.json、evidence/state.json更新。尚未完成全部16项时不宣称科学性能结论。维护脚本status/collect不恢复模拟；resume-export-fix只允许诊断明确的本次导出错误且确认旧进程已退出，其他失败拒绝重启。

## 结论边界与交接

WORKLOAD_PROGRESS.md梳理六种真机模型、1.7B/7B真实PIM校准、32B/72B/405B仅功能序列和冻结采样规则，明确旧128输出窗口的限制；科学负载是PolyBench-inspired适配，非原版GPU实现。BF16/FP32、转置预处理在ROI外、BiCG非完整求解器和PIM数据/PTE争用抽象均披露。

后续只需收集本队列状态与新完成的小文件，逐项复算后生成16项配对表。MVT未在本轮范围内，不新建侧对话定时监测。主Stage541队列不变。提交时仅包括本次experiments、reports与本日志，并在独立worktree的CHANGELOG加入索引。

## 19:33验收与启动记录

四项短gate均通过，52个小文件逐一核验SHA并在本地独立重算4项输出；原ATAX失败记录保留，未重跑。ATAX完整8+32 baseline已于19:30自动开始；此时正式完成0/16，不能报告最终收益。科学RSS约0.245GiB，与Stage541合计约1.14GiB，系统MemAvailable约46.67GiB，进程零swap，RAM小文件约4.47MiB。

## 19:37首项正式baseline通过

ATAX完整8+32 baseline于19:35通过，耗时287.954秒，16项正式完成1项；L1 Oracle已自动接续。60份小文件核对SHA，本地独立重算5项（4gate＋1正式）通过。GitHub已普通推送并核验445e00a；本次新增正式证据将追加普通提交。无完整Oracle配对，不提前报告收益。
