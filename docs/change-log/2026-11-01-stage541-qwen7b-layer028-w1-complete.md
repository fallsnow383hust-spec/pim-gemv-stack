# 2026-11-01 18:30：末层前1层四配置与前4层baseline验收

用户目标：按原授权继续Stage541剩余7B采样，独立验收、遵守资源边界并在本地和GitHub保存日志。此前107/120正式＋2gate；18:29:41检查点及18:30:10独立审计均为109/120正式＋2gate，1.7B60/60、7B49/60，余11项。新增末层前1层pc_role_stride与前4层baseline两项原计划正式结果，不是新启动小样本或扩大范围。

末层前1层预取于18:05:09完成，14,723,201周期、IPC0.292928487，相对自身14,763,871 baseline周期减少0.275470%、加速1.002762倍；对应需求walk均值76.476618周期。至此本层前1层四配置齐全，L1/STLB/预取收益8.802840%/8.526138%/0.275470%，原始自然tag、有效miss、合并等待和预取walk分开保留。

前4层baseline于18:20:08完成，14,764,578周期、IPC0.292107570，独立需求walk均值57.704193周期；正在本条件L1配对，不能用前1层baseline替代或提前计算未完成收益。末层每项退休4,312,845条、PIM227,584条；MPKI使用该层全部测量退休指令为分母。七单元尚未齐，不能发布7B总体加权误差或外推超大模型。

验收：新增两项加配对baseline共30个来源小文件SHA、原始计数、318份资源记录和6个旧子进程身份通过；最低MemAvailable42.552532GiB、最高RSS＋RAM3.514930GiB、RAM241.930886MiB、swap0。18:30:09实际resume_controller命令/start_ticks/PGID/SID及CPU2/6匹配，服务swap.max/current均0、无OOM；Windows唯一collector实际命令和启动时间2026-11-01T03:41:00.9984433Z匹配。L1生产者扫描242,000,001至247,000,001持续前进，未并发collect_once、创建新助手、重启或重跑，无新故障和修复。

来源：[审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer028-w1-complete-w4-baseline-20261101-1830.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T103009Z.json)、三个case的evidence/runs小文件、冻结POLICY/resume-plan。本地起始HEAD d1cca3c0f6638d516536b96beae1d5c406ebc85a，分支codex/pim-vecmat-20261028；远端查询恢复，返回cceca1c467a08e134a60b39586ef879025c5fb1b，待检查祖先关系后普通补同步。冻结binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493，各配置/结果SHA见审计。未扫描/hash大trace/GGUF。

源码/配置、原全层1+1输入、full_pages/2组/96周期/128B、布局、ROI、预热、Oracle和阈值未改；旧结果仅与各自同条件baseline比较。原RSS＋RAM<8GiB、系统可用≥32GiB、AS12GiB、swap0、RAM<512MiB等限额与72小时累计预算保持，服务器新增持久文件0，不影响其他项目。科学176项及6项收益误差失败保留；多case并行、超大模型真实混合trace/时序Oracle和万阶矩阵新采仍未启动。

待办：原剩余11项、七单元加权校准和最终收尾。保留此前GitHub连接失败证据；只暂存本轮小文件和新日志条目，普通push并独立核验，不force或混入其他改动。发布回执为milestones/publication-layer028-w1-complete-20261101.json。

发布补记：已核验远端cceca1c是本地祖先，无未合并远端更新。普通push与独立ls-remote确认GitHub到11c46e6875d4ede0f31629aab362868b799a575e；17:00、17:30、18:00积压内容及失败回执全部补同步，旧网络失败记录保留。本轮23个任务文件、18个原始Git blob与来源SHA一致，其他任务CHANGELOG的8行未暂存。实验继续健康推进，无需用户操作。
