# 2026-11-01 19:31：末层齐全与7B前三项加权校准

用户目标：按原计划自动完成Stage541剩余7B采样、独立验收和双份日志，保留失败及负收益。此前111/120正式＋2gate；19:29:43检查点与19:31:54现场审计为115/120正式＋2gate，1.7B60/60、7B55/60，余5项。本轮新增末层前4层预取以及head_tail前1层baseline/L1/STLB，共4个原计划正式case，非另行试跑或范围扩张。

末层前4层预取14,724,252周期、IPC0.292907579，相对自身14,764,578 baseline减少0.273127%、加速1.002739倍；末层两种预热八项齐全。head_tail前三配置分别37,354,805/33,534,067/33,670,150周期、IPC0.202205633/0.225244138/0.224333779；L1/STLB相对该单元baseline减少10.228237%/9.863939%、加速1.113936/1.109434倍。head_tail退休7,553,352条、PIM532,224条，baseline需求walk均值71.305953周期，两Oracle有效相应miss和独立PIM walk归零、walk均值null；自然tag与合并等待保留。所有收益使用同单元、同预热和同输入布局的baseline。

此前七单元不齐，不可发布7B加权误差；现在前1层baseline/L1/STLB各自齐全。从原始output.json的测量计数独立重算，21个样本和3个全层参考的output/producer/result SHA及计数、语义配对通过。使用精确有理数represented_instructions/instructions扩展，七单元系数1/1/8/9/9/1/1；累计退休128,436,313、PIM6,904,576，先加权原始计数再求IPC、MPKI、walk均值与收益，不平均速度比。独立计算与collector汇总一致。

| 前1层条件 | 加权周期 | 完整周期 | 周期误差 | 加权周期减少 | 收益误差（百分点） |
|---|---:|---:|---:|---:|---:|
| baseline | 448,955,284 | 448,658,956 | +0.066047% | — | — |
| PIM L1 | 406,131,806 | 406,006,104 | +0.030961% | 9.538473% | +0.031730 |
| PIM STLB | 407,189,487 | 407,091,646 | +0.024034% | 9.302886% | +0.038096 |

baseline加权PIM L1/STLB tag MPKI为1054.087219/26.901060，相对误差+0.339212%/−0.004023%；加权需求walk均值58.105180周期，误差+0.371441%。已评估的周期≤2%、baseline MPKI≤5%、walk≤10%、收益误差及方向门槛均通过。收益误差门槛仍为abs(sample-full)≤min(0.005,max(0.0005,0.2×abs(full)))，中性分辨率0.001；尚缺前1层预取及前4层四配置的整体校准，不宣布7B最终通过，不据局部正值删除其他层负收益。仅适用既有1+1 decode与当前布局，非长上下文/大模型认证。

审计口径校正：首次手工检查将POLICY的规范化JSON计划哈希误当文件字节哈希，断言退出且未生成结果；查验prepare.py/policy.py后按sort_keys及紧凑分隔符重算，匹配冻结计划SHA bc18533e57818e8550efa8a3f43c800d1e1fd808f3ddce74a8e5d1eff2d2cc51。实际计划对象与settings一致，无实验配置变化。新审计同时保留文件字节SHA和规范化SHA，未修改原POLICY。

本轮4个新case及配对baseline共50个来源小文件SHA、原始计数、663份资源及10个旧子进程身份核验通过；最低MemAvailable42.543987GiB、最高RSS＋RAM3.516351GiB、RAM308.572856MiB、swap0。19:31实际resume_controller命令/start_ticks/PGID/SID匹配，单模拟器CPU6、输入CPU2，服务memory.swap.max/current均0且无OOM。Windows collector PID13376完整命令与启动时间2026-11-01T03:41:00.9984433Z匹配。原控制器19:29:02已自动进入head_tail前1层预取，输入扫描248,000,001至252,000,001前进；没有重启、重跑、并发collect_once或运行故障。

新head_tail缓存259,596,940字节，SHA 2b27c9c4563d98369515c37a88424673ae272d3bc0d62fb9ac4f29935b4bc3d6，既有collector传输验收回执与archive-ack及本地大小匹配；本轮只读小回执和stat，没有再次读取/hash样本或旧trace/GGUF。来源：[case审计](../../reports/stage541-layer-sampling/milestones/resume-audit-20261101-1930.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T113154Z.json)、[独立加权审计](../../reports/stage541-layer-sampling/milestones/qwen7b-w1-partial-calibration-20261101-1930.json)、[样本回执](../../reports/stage541-layer-sampling/milestones/qwen7b-head_tail-archive-receipt-20261101-1930.json)，以及冻结POLICY、plan、settings和evidence/runs小文件。

本地起始HEAD 2556ddf3fca8ae43d54f828310fc5dc31d5484d4，分支codex/pim-vecmat-20261028。冻结binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493，配置和输出SHA见审计。源码、Oracle、全层1+1输入、full_pages/2组/96周期/128B、布局、ROI、预热、选层和阈值未改；旧结果仍只按自身同条件baseline比较。

RSS＋RAM<8GiB、MemAvailable≥32GiB、AS12GiB、swap0、RAM<512MiB、单缓存<384MiB、本地新trace<8GiB、服务器新增持久文件0和case12h/准备6h保持。累计72h仍计旧89896秒和本次03:40:04Z起的实际控制器运行（含归档等待），未重新起算。科学Stage542已完成176项及其6项收益误差失败原样保留，不重启；多case并行、超大模型真实混合trace/时序Oracle及新矩阵实验未启动。

待办：剩余5项、前1/4层全部加权误差及收益排序、最终无残留核验和同步后才删除监测。GitHub预检遇到10秒低速超时，本地证据已保存；按原授权只暂存本轮小文件，普通push并独立核验，失败如实记录，不force，不混入其他任务CHANGELOG的8行或其他工作区改动。发布回执为milestones/publication-head-tail-partial-calibration-20261101.json。

19:36发布补记：本轮内容已本地提交48e079e8df1ea85ac2250e78e253c1cb6d4b7636，43个任务文件、36个原始Git blob与来源SHA一致。普通push因github.com:443连接失败（21058ms）退出128，故**本地已保存、GitHub未同步**；回执保留原始错误。上轮已核验的远端为2556ddf，本轮没有声称远端前进。只追加本日志及发布回执的本地提交，下轮普通监测再同步；实验与collector不受影响，不重启或重跑。
