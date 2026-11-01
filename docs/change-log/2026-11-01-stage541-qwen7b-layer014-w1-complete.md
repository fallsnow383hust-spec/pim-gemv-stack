# 2026-11-01 15:30：第14层前1层预热四配置完成

用户目标：持续完成原Stage541剩余7B采样，按冻结定义独立验收和双份保存日志。此前记录87/120正式＋2gate；本次15:28:56检查点及15:30:06独立审计均为92/120正式＋2gate，1.7B60/60、7B32/60，余28项。新增5个正式结果：第5层前4层pc_role_stride，以及第14层前1层baseline/L1/STLB/pc_role_stride；不是另行启动的小样本试跑。

第5层前4层预取为14,616,973周期、IPC0.294709377，相对其自身14,651,442 baseline周期减少0.235260%、加速1.002358倍；至此第5层两种预热八项齐全。第14层前1层baseline/L1/STLB/预取周期依次14,641,741/13,241,327/13,273,664/14,648,894，相对该单元baseline收益为9.564532%/9.343677%/−0.048853%。预取多7,153周期，幅度低于0.1个百分点分辨线，不宣称提速，负值保持。

六项审计窗口均退休4,307,759条、PIM227,584条。第14层baseline独立需求walk均值56.621832周期，预取76.458062周期；L1/STLB的对应有效miss及独立walk按Oracle定义归零，walk均值null。MPKI分母为全部测量退休CPU＋PIM指令，自然tag、有效miss、合并等待及预取walk分开保留。不能跨预热或跨层混用baseline，七单元仍未齐，尚不能发布7B整体采样误差。

验收：5个新结果及第5层配对baseline共60个来源小文件SHA、原始计数、612份资源记录和12个旧子进程身份通过。最低MemAvailable42.989803GiB、最高RSS＋RAM3.131293GiB、RAM233.166509MiB、swap0。15:30现场resume_controller完整命令/start_ticks/PGID/SID、CPU2/6和Windows collector完整命令/启动时间匹配，服务memory.swap.max/current均0、无OOM。当前已于15:26:09自动进入第14层前4层baseline，扫描169,000,001至174,000,001持续前进，没有并发collect_once或新增助手。

来源与版本：[六项审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer014-w1-and-layer005-stride-20261101-1530.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T073006Z.json)、各case evidence/runs中的小型原始结果和配置、原POLICY及resume-plan。起始Git和远端均为394c649d9f5ad1f1574908e3559b48f2886ffb5a，分支codex/pim-vecmat-20261028。模拟器SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493，各输入/配置/结果SHA见审计。

新样本归档：第5层191,608,582字节/SHA119295b039fcf54881d81654cf6eb99a689a122d86e82279419ae2a7173858b7；第14层192,028,658字节/SHAa52d77ff2f6281cb6f8d58bfe8a8ac2e920b21900606ccb51151f93fa6438114。SHA来源为collector先前传输验收回执，本轮仅复核小回执、对应文件大小和当前第14层服务器确认，不重新hash大trace。归档回执副本见milestones/qwen7b-layer005-layer014-archive-receipts-20261101-1530.json；大trace不进入Git。

定义未变：原全层1+1 decode、full_pages/2组/96周期/128B、地址布局、ROI、预热、选层、Oracle及阈值不变，旧结果仍按各自同条件baseline比较。RSS＋RAM<8GiB、系统余量≥32GiB、AS12GiB、零swap、RAM<512MiB等和72小时累计预算保持；服务器没有新增持久文件，不影响Virtuoso。未修改代码/配置、重启或重跑；未出现新故障，无需修复。

待办：继续原剩余28项及最终加权校准；科学176项和6项收益误差失败保持历史，不重跑；多case并行、超大模型真实混合trace及时序Oracle/PTW、万阶矩阵新采均未启动。仅暂存本轮小文件与新日志条目，保留工作区其他修改，普通commit/push并独立核验；发布状态见milestones/publication-layer014-w1-complete-20261101.json。

发布补记：普通push与独立ls-remote已核验GitHub到8525b7d9dac05ff3be515482f7f03c3ddcbc27a5。本轮51个任务文件，45个原始Git blob与来源SHA一致；其他任务CHANGELOG的8行与工作区修改保持未暂存。无新故障、无资源触线，原队列正常接续，无需用户操作。
