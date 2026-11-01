# 2026-11-01 15:00：第5层前4层预热STLB配对验收

用户目标：持续推进已经授权的Stage541剩余7B采样，保持原范围、资源限制和独立验收，正常推进无需打扰用户。本轮由迁入本窗口的stage541-7b监测执行，没有创建新监测、启动新队列或并发collect_once。

修改前报告为86/120正式＋2gate，当前STLB运行。此次14:58:55本地检查点及15:00:05独立审计均为87/120正式＋2gate：1.7B60/60、7B27/60，余33项。新增qwen7b-layer-005-w4-pim_stlb于14:47:26完成，原控制器自动接续同单元步长预取。这里只验收原计划的新完成项，不重跑已有测量；不是另行小样本试跑或扩大实验范围。

同单元前4层预热baseline为14,651,442周期，STLB为13,274,269周期、IPC0.324519490；周期减少9.399573%，加速1.103748倍。有效PIM STLB miss与独立需求walk为0，walk均值null；有效PIM L1 MPKI1014.402152，自然tag及合并等待保持独立统计。不能用前1层预热baseline替代，七单元未齐，不给7B最终加权采样误差或超大模型结论。

验收：baseline/STLB两项20个来源小文件SHA、原始计数、323份资源记录和4个已结束子进程实际身份通过；最低MemAvailable43.220539GiB、最高RSS＋RAM3.008022GiB、RAM230.463499MiB、进程swap0。15:00:04现场resume_controller.py实际命令/start_ticks/PGID/SID及CPU2/6匹配，生产者扫描143,000,001至148,000,001前进；cgroup memory.swap.max/current均0，无OOM。Windows collector完整命令与StartTime=2026-11-01T03:41:00.9984433Z匹配，未另行启动收集器。

源码/配置/数据来源：[配对审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer005-w4-stlb-20261101-1500.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T070004Z.json)、各case的evidence/runs小型原始文件、冻结POLICY与resume-plan。起始Git HEAD及远端均为c248181630bbd31de35c463a2aaf892a2670ac7e，分支codex/pim-vecmat-20261028。模拟器SHA256 a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，转换器963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493；审计保留本次配置/输出各自SHA。

定义与比较边界：full_pages、2组、96周期、128B、原真实全层1+1输入、ROI、布局、预热、Oracle及baseline均未改变，因此仍按同条件配对比较，不跨旧布局/模型混算。RSS＋RAM<8GiB、系统可用≥32GiB、AS12GiB、swap0、RAM<512MiB等原限额与72小时累计预算不变；未扫描/hash旧大trace或GGUF，不影响其他项目。

本轮未发现新验收失败，无修复、重启或重跑。科学176项完成及历史6项收益误差失败保持；多case并行、超大模型真实混合采样/时序Oracle和万阶矩阵新采仍未启动。待办为原剩余33项及最终校准。仅暂存本轮小结果、审计、报告及日志，其他工作区修改保留，普通commit/push；发布结果见milestones/publication-layer005-w4-stlb-20261101.json。

发布补记：普通push与独立ls-remote核验GitHub到8b16e57724526ce4d5ed82f3826c943b0ecc50a3；14个任务文件、9个原始Git blob与来源SHA一致。其他任务CHANGELOG的8行和其余工作区改动未暂存。队列健康推进、无新故障，不需要用户操作。
