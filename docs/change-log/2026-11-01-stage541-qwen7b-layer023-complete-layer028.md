# 2026-11-01 18:00：第23层两种预热齐全与末层Oracle验收

用户目标：继续原Stage541剩余7B采样，守住冻结定义和资源限额，独立验收并双份保存日志。此前103/120正式＋2gate；17:59:43检查点及18:00:12独立审计均为107/120正式＋2gate，1.7B60/60、7B47/60，余13项。新增第23层前4层预取和第28层前1层baseline/L1/STLB四项原计划正式结果，不是新启动的小样本或实验范围扩张。

第23层前4层pc_role_stride为14,600,706周期、IPC0.295037719，相对自身14,632,894 baseline周期减少0.219970%、加速1.002205倍。至此该层前1/4层两种预热八项齐全，控制器按原计划归档样本并生成末层样本，未重跑。

第28层前1层baseline/L1/STLB周期为14,763,871/13,464,231/13,505,083，IPC0.292121558/0.320318702/0.319349759；L1/STLB相对自身baseline周期减少8.802840%/8.526138%，加速1.096525/1.093208倍。每项退休4,312,845条、PIM227,584条，MPKI分母必须使用末层全部测量退休指令，不能沿用其他层的4,307,759条。baseline独立需求walk均值57.703070周期；Oracle对应有效miss及独立PIM walk归零、walk均值null，自然tag与合并等待另列。末层预取/前4层/head_tail未齐，七单元加权原始计数尚不能完成，不发布整体采样误差或超大模型结论。

验收：新四项与第23层配对baseline共50个来源小文件SHA、原始计数、554份资源记录和10个旧子进程实际身份通过。最低MemAvailable43.284710GiB、最高RSS＋RAM2.806218GiB、RAM240.974231MiB，swap0。18:00:12 resume_controller完整命令/start_ticks/PGID/SID及CPU2/6匹配，服务swap.max/current均0、无OOM；Windows唯一collector命令和启动时间2026-11-01T03:41:00.9984433Z匹配。17:59:08自动进入末层预取，生产者扫描244,000,001至245,000,001前进。没有新故障、修复、重启、第二助手或并发collect_once。

来源：[独立审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer023-final-layer028-oracles-20261101-1800.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T100012Z.json)、各case evidence/runs小结果/配置、POLICY和resume-plan。起始HEAD fbb96e9ee4553303b503c47f45d0075a600fcb31，分支codex/pim-vecmat-20261028。冻结binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493，配置/结果SHA见审计。

末层新样本192,741,439字节，SHA057b4722df9c5bbdca9f6504af6f22a3c8d73e0632ac72a62e5e33180f97da0e来自collector既有传输校验；本轮只核对小回执、当前服务器确认和本地大小，未重读/hash trace/GGUF。副本见milestones/qwen7b-layer028-archive-receipt-20261101-1800.json，大trace不进入Git。

源码/配置、原全层1+1输入、full_pages/2组/96周期/128B、布局、ROI、预热、Oracle、选层和阈值未改；旧结果仍只与各自同条件baseline比较。RSS＋RAM<8GiB、系统余量≥32GiB、AS12GiB、swap0、RAM<512MiB等和72小时累计预算保持，服务器新增持久文件0，不影响其他项目。科学176项及6项收益误差失败保持历史；多case并行、超大模型真实混合trace/时序Oracle、万阶矩阵新采仍未启动。

待办：原剩余13项、七单元加权校准及收尾。GitHub本轮预查询低速超时，按普通push重试并保存结果；未核验远端前不能称同步。仅暂存本轮小文件与新日志条目，保留其他修改，不force；发布回执为milestones/publication-layer023-complete-layer028-20261101.json。

发布补记：内容提交7b31adaa226f22a2f7ee1486f16a245e22d6b888已本地保存；42个任务文件、36个原始Git blob与来源SHA一致，其他任务CHANGELOG的8行未暂存。预查询低速超时，普通push在21.094秒后仍无法连接GitHub:443；**本地已保存、GitHub未同步本轮及此前积压**。保留失败回执，下轮普通重试；原队列和collector健康推进，无需用户操作。
