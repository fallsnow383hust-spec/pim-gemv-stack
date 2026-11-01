# 2026-11-01 17:01：第23层前1层四配置及前4层baseline验收

用户目标：按原授权持续完成Stage541剩余7B采样，保持独立验收、资源边界及本地/GitHub日志，正常推进保持安静。此前97/120正式＋2gate；本轮17:01独立审计达到101/120正式＋2gate，1.7B60/60、7B41/60，余19项。新增第23层前1层L1/STLB/pc_role_stride和前4层baseline四个原计划正式结果，非新启动小样本或扩大范围。

前1层配对baseline14,633,736周期，L1/STLB/预取分别13,240,652/13,271,917/14,601,148周期，IPC0.325343420/0.324577000/0.295028788；相对自身baseline周期减少9.519674%/9.306024%/0.222691%，加速1.105213/1.102609/1.002232倍。Oracle的相应有效miss与独立PIM walk按语义归零，walk均值null；预取需求walk均值75.190758周期，原始自然tag、有效miss、合并等待和预取walk分别保留。收益只覆盖此窗口，不外推7B整体。

前4层baseline于16:59:56完成，为14,632,894周期、IPC0.294388724、独立需求walk均值57.051040周期；已自动接续同条件L1。不能使用前1层baseline计算其收益。七单元尚未齐，不给最终加权误差或超大模型结论。

验收：4个新结果及配对baseline共50个来源小文件SHA、原始计数、431份资源记录与10个旧子进程身份通过；最低MemAvailable42.865311GiB、最高RSS＋RAM2.803039GiB、RAM237.785991MiB、进程swap0。17:00:06实际resume_controller命令/start_ticks/PGID/SID、CPU2/6和cgroup swap.max/current均正常，无OOM；Windows collector实际命令及启动时间2026-11-01T03:41:00.9984433Z匹配。新L1生产者扫描23,000,001至28,000,001，当时emitted为0，准确表示启动后的跳过窗口前缀阶段，不能据空模拟器日志判定停止。

初查时服务器刚完成前4层baseline，本地collector检查点尚为100项。等待现有collector自然回传后再做该项独立验收，未并发collect_once、启动新助手或重跑；这是正常收集延迟，没有故障或修复。现场与结果来源：[前1层审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer023-w1-complete-20261101-1700.json)、[前4层baseline审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer023-w4-baseline-20261101-1700.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T090006Z.json)、各case的evidence/runs小文件、冻结POLICY/resume-plan。

版本：起始Git cceca1c467a08e134a60b39586ef879025c5fb1b，分支codex/pim-vecmat-20261028；冻结binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493，配置/输出SHA见审计。没有扫描/hash旧大trace/GGUF。源码、配置、全层1+1输入、full_pages/2组/96周期/128B、布局、ROI、预热、Oracle和阈值未改，旧结果仅与各自同条件baseline比较。

原RSS＋RAM<8GiB、系统可用≥32GiB、AS12GiB、swap0、RAM<512MiB等限额和72小时累计预算不变，未新增服务器持久文件或影响其他项目。科学176项及6项收益误差失败保留；多case并行、超大模型真实混合trace/时序Oracle和万阶矩阵新采仍未启动。

待办：原剩余19项、七单元加权校准与最终收尾。本轮远端预查询连接GitHub:443在21.088秒后失败；普通push另行尝试，失败须写明本地已保存、GitHub未同步，不混同实验异常。只暂存本轮小文件和新日志条目，不force、不混入其他改动；发布回执为milestones/publication-layer023-w1-complete-20261101.json。

发布补记：内容提交6e77a82cb004f0f7a360c34834f12654e2661aa1已本地保存；42个任务文件、36个原始Git blob与来源SHA一致，其他任务CHANGELOG的8行未暂存。预查询连接失败后，普通push在21.159秒后仍无法连接GitHub:443；**本地已保存、GitHub未同步本轮**。保留失败回执，下轮普通重试；原实验队列、collector和唯一监测继续健康运行，无需用户操作。
