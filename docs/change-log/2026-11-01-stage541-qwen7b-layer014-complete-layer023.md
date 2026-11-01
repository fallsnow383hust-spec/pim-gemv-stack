# 2026-11-01 16:30：第14层两种预热齐全与第23层baseline验收

用户目标：按原授权持续接续Stage541剩余7B采样，独立验收并同步实验日志，正常推进保持安静。此前94/120正式＋2gate；本轮16:29:52检查点和16:30审计为97/120正式＋2gate，1.7B60/60、7B37/60，余23项。新增第14层前4层STLB、pc_role_stride及第23层前1层baseline三个原计划正式结果，不是新实验或另行小样本试跑。

第14层前4层STLB为13,273,995周期、IPC0.324526188，相对自身14,640,725 baseline减少9.335125%、加速1.102963倍；预取为14,649,213周期、IPC0.294060780，周期减少−0.057975%、加速0.999421倍，负值保留。此前前1层预热STLB/预取为9.343677%/−0.048853%，不能跨预热代用baseline。STLB有效miss与独立PIM walk归零，walk均值null；预取需求walk均值76.427949周期，需求与预取walk、自然tag和有效miss分开保留。两组预取变化都低于0.1个百分点分辨线，不宣称提速。七单元尚未齐，不发布7B整体加权误差。

第14层两种预热八项齐全、原样本本地归档确认后，控制器自动生成第23层样本。第23层baseline于16:29:24完成，14,633,736周期、IPC0.294371786、有效L1/STLB MPKI1053.026411/26.439269、独立需求walk均值57.018324周期。正在运行同单元L1，没有重跑或使用前层baseline配对。16:30:21现场resume_controller真实命令/start_ticks/PGID/SID及CPU2/6匹配，L1扫描223,000,001至224,000,001前进；Windows collector命令和启动时间2026-11-01T03:41:00.9984433Z匹配，未启动第二助手或并发collect_once。

验收：新增三项和第14层配对baseline共40个来源小文件SHA、原始计数、585份资源及8个旧子进程实际身份通过。最低MemAvailable35.531204GiB，最高RSS＋RAM3.084056GiB、RAM235.942975MiB，进程swap0，服务swap.max/current均0、无OOM；仍在原阈值内，没有故障修复、重启、重跑或放宽预算。

来源：[第14层审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer014-w4-final-20261101-1630.json)、[第23层审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer023-w1-baseline-20261101-1630.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T083021Z.json)、各case的evidence/runs小结果/配置及冻结POLICY/resume-plan。本地起始HEAD f64f0f72d36986047a10790016631ebc3cf14c77；远端预查询恢复，仍为祖先f12de9f64dee04e7f3b4c46d83bd6eb48af25b73，没有未合并远端更新。分支codex/pim-vecmat-20261028，上一轮未同步提交待本轮普通push补传。

冻结binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493；各配置/结果SHA见审计。第23层新样本192,376,333字节，SHA13cf16516b559316922f5fdbead6a5c7d7f9885cca54be8ddb22771fc5a51f7f来自collector既有传输校验，本轮只检查小回执/确认和文件大小，未重读/hash trace或GGUF。回执副本见milestones/qwen7b-layer023-archive-receipt-20261101-1630.json；trace不进入Git。

源码/配置与定义未改：原全层1+1 decode、full_pages、2组、96周期、128B、布局、ROI、预热、Oracle及阈值不变；旧结果继续仅与各自同条件baseline比较，不跨旧布局混算。RSS＋RAM<8GiB、系统余量≥32GiB、AS12GiB、swap0、RAM<512MiB等和72小时累计预算保持，服务器新增持久文件0，不影响Virtuoso。科学176项及6项收益误差失败保留；多case并行、超大模型真实混合trace/时序Oracle、万阶矩阵新采仍未启动。

待办：原剩余23项、最终七单元加权校准及收尾。只暂存本轮小文件与日志，不混入其他工作区改动，普通commit/push并独立核验；发布回执为milestones/publication-layer014-complete-layer023-20261101.json。上一轮连接失败证据保留，不能在远端验证前称已经补同步。

发布补记：普通push与独立ls-remote核验GitHub到74b1caeee63655020bcfc2c6cd9f275bce75ded5，包含上一轮未同步的ad403ed和f64f0f7；原连接失败证据保留。本轮34个任务文件、27个原始Git blob与来源SHA一致，其他任务CHANGELOG的8行未暂存。原队列、collector和唯一监测健康推进，无需用户操作。
