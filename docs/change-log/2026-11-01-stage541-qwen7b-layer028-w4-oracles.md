# 2026-11-01 19:00：末层前4层双Oracle验收

用户目标：持续完成原Stage541剩余7B采样，独立验收并双份保存日志，正常推进保持安静。此前109/120正式＋2gate；18:59:37检查点与19:00:10独立审计均为111/120正式＋2gate，1.7B60/60、7B51/60，余9项。新增末层前4层L1/STLB两项原计划正式结果，非另行小样本试跑或扩大实验范围。

L1/STLB于18:32:46/18:45:59完成，13,462,183/13,504,600周期，IPC0.320367432/0.319361181；相对本条件14,764,578 baseline减少8.821078%/8.533789%，加速1.096745/1.093300倍。Oracle对应有效miss与独立PIM walk归零、walk均值null；STLB条件有效PIM L1 MPKI1010.601587，原始自然tag和合并等待分别保留。末层每项退休4,312,845条、PIM227,584条，MPKI使用本层分母，不跨层/预热借baseline。前4层预取与head_tail尚未齐，不给7B最终加权误差或超大模型结论。

验收：两项新结果加baseline共30个小文件SHA、原始计数、488份资源和6个旧子进程身份通过；最低MemAvailable42.552532GiB、最高RSS＋RAM3.514930GiB、RAM242.911013MiB、swap0。19:00现场resume_controller命令/start_ticks/PGID/SID、CPU2/6及cgroup零swap/无OOM正常；Windows唯一collector命令与启动时间2026-11-01T03:41:00.9984433Z匹配。原控制器18:45:59自动接续预取，扫描244,000,001至249,000,001前进，无新故障、修复、重启、重跑或并发收集。

来源：[审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer028-w4-oracles-20261101-1900.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T110010Z.json)、各case evidence/runs小结果/配置、POLICY与resume-plan。本地和远端起始HEAD均为716245e755626c48a86383d5815739079db6a72a，分支codex/pim-vecmat-20261028。冻结binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493，配置/输出SHA在审计中保存；未扫描/hash大trace或GGUF。

源码/配置、原全层1+1输入、full_pages/2组/96周期/128B、布局、ROI、预热、Oracle及阈值未改，旧结果仅在各自同条件baseline下比较。RSS＋RAM<8GiB、系统余量≥32GiB、AS12GiB、swap0、RAM<512MiB等和72小时累计预算保持，服务器新增持久文件0，不影响其他项目。科学176项及6项收益误差失败保留；多case并行、超大模型真实混合trace/时序Oracle和万阶矩阵新采未启动。

待办：原剩余9项、七单元加权校准及最终收尾。只暂存本轮小文件和日志条目，普通push并核验，不force、不混入其他工作区改动；失败保留并如实标明未同步。发布回执为milestones/publication-layer028-w4-oracles-20261101.json。

发布补记：普通push与独立ls-remote核验GitHub到d019530195f83ba238253acb6aaa70ed7490c253；23个任务文件、18个原始Git blob与来源SHA一致，其他任务CHANGELOG的8行未暂存。队列、collector及唯一监测健康推进，无需用户操作。
