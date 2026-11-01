# 2026-11-01 20:00：前1层预取校准未通过，继续原剩余3项

用户目标：继续原Stage541剩余7B采样，独立验收、保留失败和负收益、同步实验日志，不为通过校准修改实验定义。此前115/120正式＋2gate；19:59:41检查点和20:00:17独立审计为117/120正式＋2gate，1.7B60/60、7B57/60，余3项。新增head_tail前1层预取与前4层baseline均为原计划正式case；输入/资源/计数验收通过不等于采样性能校准通过。

head_tail前1层预取于19:38:49完成：37,221,021周期、IPC0.202932424，对比自身37,354,805 baseline减少0.358144%、加速1.003594倍。需求walk均值109.689197周期，有效L1/STLB MPKI1391.664787/35.231113；预取walk独立记录。前4层baseline于19:57:14完成：37,353,941周期、IPC0.202210310、需求walk均值71.289817周期。两项均退休7,553,352条、PIM532,224条，使用自身窗口分母，不借其他单元或预热baseline。

前1层四配置的七单元已齐。在上轮baseline/L1/STLB三项已校准基础上，本轮独立复算前1层baseline/预取及前4层baseline：23个原始case、73个小来源文件，验证output/producer/result SHA、原始守恒、语义输入身份和布局。按represented_instructions/instructions的精确有理数扩展，七单元系数仍1/1/8/9/9/1/1；累计128,436,313条退休指令及6,904,576条PIM指令。先加权原始周期与计数，再求IPC、MPKI、walk均值及收益，结果与collector一致，不平均速度比。

前1层预取加权周期448,268,818，完整参考448,403,327，周期相对误差−0.029997%通过2%门槛。加权baseline448,955,284，完整baseline448,658,956；因此预取加权收益0.152903%，完整收益0.056976%，误差+0.095927个百分点。冻结收益误差门槛abs(sample-full)≤min(0.005,max(0.0005,0.2×abs(full)))在此为0.05个百分点，实际超限。完整收益小于0.1个百分点中性分辨率，样本收益却大于该值，故reduction_error_gate及sign_gate均false；这里sign_gate失败表示中性分类不一致，非收益正负翻转。

结论：前1层采样的预取周期误差很小，但不能可靠分辨完整参考中的微小预取效应；不得宣称7B前1层全部校准通过或预取已有明确收益。此前baseline/L1/STLB通过的结论和各层负收益保留。这是正式校准失败证据，非进程/输入故障，不修定义、不增加预热、不换层、不重跑；原前4层余3项照常完成后再形成最终报告。

前4层baseline加权448,831,165周期，误差+0.038383%；PIM L1/STLB tag MPKI1055.020514/26.900702，相对误差+0.428053%/−0.005354%；独立需求walk均值58.086343周期，相对误差+0.338903%。周期≤2%、baseline MPKI≤5%、walk≤10%门槛均通过。前1层预取加权需求walk为77.978290周期，需求/预取walk及自然tag/有效miss分别保存，不能用需求walk减少推导性能收益。前4层干预条件未齐，不给其加权收益或排序。

运行验收：2个新增case和前1层自身baseline共30个来源小文件SHA、445份资源、6个旧子进程实际身份核验通过；最低MemAvailable41.579605GiB、最高RSS＋RAM3.052537GiB、RAM309.560367MiB、swap0。20:00实际resume_controller完整命令/start_ticks/PGID/SID与启动记录匹配，producer CPU2、单模拟器CPU6，服务memory.swap.max/current均0、无OOM。Windows唯一collector PID13376完整命令与StartTime 2026-11-01T03:41:00.9984433Z匹配；前4层L1已自动接续，输入扫描233,000,001至238,000,001前进。未并发collect_once、重启控制器或重跑case。

来源：[case审计](../../reports/stage541-layer-sampling/milestones/qwen7b-head-tail-w1-complete-w4-baseline-20261101-2000.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T120016Z.json)、[独立加权及失败证据](../../reports/stage541-layer-sampling/milestones/qwen7b-w1-complete-w4-baseline-calibration-20261101-2000.json)、冻结POLICY/plan/settings与各case小结果文件。binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493、规范化计划SHA bc18533e57818e8550efa8a3f43c800d1e1fd808f3ddce74a8e5d1eff2d2cc51未变，其他来源SHA见审计。没有读取/hash大trace或GGUF。

源码、配置、全层1+1 decode、full_pages/2组/96周期/128B、布局、Oracle、预热/测量窗口、选层和门槛不变；历史结果只按自身同输入布局baseline比较。RSS＋RAM<8GiB、可用内存≥32GiB、AS12GiB、swap0、RAM<512MiB、单缓存<384MiB、本地新trace<8GiB、服务器新增持久文件0、case12h/准备6h保持；72h累计预算仍计旧89896秒与本次实际运行，不重置。Stage542的176项及既有6项收益误差失败保留，不重启；不外推到长上下文/超大模型，不启动新模型或硬件范围。

本地起始HEAD a4c8ff98bbd9874c35fdbff59bb4dd2bfc0e8460，分支codex/pim-vecmat-20261028；本轮远端预检恢复，HEAD为2556ddf3fca8ae43d54f828310fc5dc31d5484d4，上轮两项本地提交尚未同步。先核验祖先关系，仅暂存本任务小文件，普通push补齐日志并独立核验；不force、不合并默认分支、不混入其他工作区或CHANGELOG的8行改动。发布回执为milestones/publication-w1-calibration-stride-failure-20261101.json。

待办：原前4层L1/STLB/预取3项、完整误差与收益排序报告、同步和实际无残留核验后才删除监测。校准失败保留到最终报告，普通接续无需用户操作。

20:04发布补记：24个任务文件已提交c6b6c01041bf313a0d698a16a76ca07574d1203d，18个原始Git blob与来源SHA一致，远端预检HEAD确为本地祖先。普通push发生curl55连接中断、sideband断开，50秒上限退出124；输出中的Everything up-to-date不能作为成功证明。随后独立ls-remote又因github.com:443连接失败（21099ms）退出1，无法确认服务端是否接收。故按**本地已保存、GitHub未同步（尚未确认）**记录，不声称双份完成，回执保留完整错误。只追加本日志和回执的本地提交，下轮继续普通同步；原实验及collector健康，科学校准失败证据不删改。
