# 2026-11-01 17:30：第23层前4层L1/STLB配对验收

用户目标：持续接续原Stage541剩余7B采样，按冻结条件独立验收、双份保存实验日志，正常推进保持安静。此前101/120正式＋2gate；17:29:41检查点和17:30:02独立审计均为103/120正式＋2gate，1.7B60/60、7B43/60，余17项。本轮新增同单元前4层L1与STLB两项原计划正式结果，不另行启动小样本或扩大实验范围。

L1于17:12:24完成，13,239,184周期、IPC0.325379495；STLB于17:25:27完成，13,272,613周期、IPC0.324559979。相对同条件14,632,894 baseline，周期减少9.524500%/9.296049%、加速1.105272/1.102488倍。对应Oracle有效miss及独立PIM walk归零，walk均值null；STLB条件有效PIM L1 MPKI1016.103269，原始自然tag、有效miss和合并等待分开保留。前1层配对9.519674%/9.306024%不能交叉代用baseline，七单元尚未齐，不给7B最终加权采样误差或超大模型结论。

验收：新增两项与配对baseline共30个来源小文件SHA、原始计数、483份资源记录及6个旧子进程身份通过。最低MemAvailable43.293156GiB、最高RSS＋RAM2.803889GiB、RAM238.762528MiB、进程swap0。17:30:01实际resume_controller命令/start_ticks/PGID/SID和CPU2/6匹配，cgroup swap.max/current均0、无OOM；唯一Windows collector命令及启动时间2026-11-01T03:41:00.9984433Z匹配。原控制器17:25:27自动进入步长预取，生产者扫描209,000,001至214,000,001前进，没有并发collect_once、启动第二助手、重启或重跑。

来源：[审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer023-w4-oracles-20261101-1730.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T093001Z.json)、三个case evidence/runs小结果/配置、冻结POLICY与resume-plan。本地起始HEAD ad8a14a4957f91222bbbd48376d110595b341830，分支codex/pim-vecmat-20261028；上一轮内容及失败回执尚待普通push补同步。冻结binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493；配置/结果各自SHA在审计中保存。未扫描/hash旧大trace/GGUF。

源码、配置、原全层1+1输入、full_pages/2组/96周期/128B、布局、ROI、预热、Oracle和阈值保持；旧结果仍只与各自同输入/布局/预热baseline比较。原RSS＋RAM<8GiB、系统可用≥32GiB、AS12GiB、swap0、RAM<512MiB等及72小时累计预算未变，服务器新增持久文件0，不影响其他项目。没有新验收或资源失败，无修复。科学176项与6项收益误差失败保留；多case并行、超大模型真实混合trace/时序Oracle、万阶矩阵新采仍未启动。

待办：继续原17项、七单元加权校准及收尾。只暂存本轮小文件和新日志条目，保留其他工作区改动，普通push并独立核验，不force。网络失败保留并明确本地已保存/GitHub未同步；本轮发布回执为milestones/publication-layer023-w4-oracles-20261101.json。

发布补记：内容提交9b3936597173cfbaec7b2952811dcdf167bf8305已本地保存；23个任务文件、18个原始Git blob与来源SHA一致，其他任务CHANGELOG的8行未暂存。预查询低速超时，普通push在21.134秒后仍无法连接GitHub:443；**本地已保存、GitHub未同步本轮及上一轮积压**。保留失败回执，下轮普通重试；实验队列、collector和唯一监测继续健康运行，无需用户操作。
