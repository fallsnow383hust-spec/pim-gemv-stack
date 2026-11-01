# 2026-11-01 14:30：第5层前4层预热baseline验收

继续用户已授权的Stage541原7B采样队列，不启动新模型或更改采样定义。最新正式完成85/120＋2gate，1.7B60/60、7B25/60，余35项。qwen7b-layer-005-w4-baseline于14:22:46完成，同一控制器自动接续本单元PIM L1 Oracle；14:30现场命令、start_ticks、PGID/SID、CPU2/6绑定一致，输入扫描139,000,001至144,000,001持续前进。

新增baseline为14,651,442周期、IPC0.294016043，退休4,307,759条、PIM227,584条。有效L1/STLB MPKI为1017.398606/26.438805，分母均为全部测量退休指令；独立需求walk平均57.352984周期。原始自然tag、有效miss、合并等待和PTE层级分别保留。没有用前1层预热baseline代替本条件，Oracle/预取收益待其自身配对完成；7B七单元仍未齐，不给全模型采样误差。

独立核验10个来源小文件SHA、原始计数和172份资源；2个旧子进程实际身份已不存在。最低MemAvailable43.320309GiB，最高RSS＋RAM2.794999GiB、RAM229.498396MiB，swap0。当前控制器服务memory.swap.max/current均0、无OOM，本地collector完整命令和StartTime匹配。只读核验未并发collect_once，也未重跑或重启任何case。

来源：[独立审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer005-w4-baseline-20261101-1430.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T063028Z.json)。冻结binary SHA为a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe；full_pages、2组、96周期、128B和所有原限制不变。没有扫描/hash旧大输入。

14:16的交接ZIP保持冻结84项，不因继续运行覆写历史快照；实时状态以最新检查点为准。科学176项已完成且未重启。此次新增的是一个baseline完成，正常接续，无需用户操作或重复提醒。

仅暂存本次新增小结果、审计、报告与日志，普通commit/push；此前交接的GitHub连接失败记录保留，发布结果见本轮publication回执，不将连接尝试写成已同步。

发布补记：内容已本地提交`b576b9fc1dbf2dd7b01c42e29bb8944368a08ae6`，9个原始Git blob与来源SHA相等，未暂存其他任务变更。GitHub只读查询仍低速超时，普通push在21.098秒后无法连接443；**本地已保存、GitHub未同步本轮及此前交接提交**。保留[回执](../../reports/stage541-layer-sampling/milestones/publication-layer005-w4-baseline-20261101.json)，后续普通重试。实验正常自动推进，不需要用户操作。
