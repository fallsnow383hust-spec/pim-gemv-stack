# 2026-11-01 20:30：前4层双Oracle校准通过，余最后1项

用户目标：完成原Stage541剩余7B采样，独立验收、保存失败及负收益，并在本地/GitHub留存日志。此前117/120正式＋2gate；20:29:39检查点与20:30:09现场审计均为119/120正式＋2gate，1.7B60/60、7B59/60，余head_tail前4层pc_role_stride一项。新增L1/STLB两项为原计划正式case，非额外试跑；输入/资源验收与采样性能校准分开判断。

head_tail前4层L1/STLB于20:12:37/20:28:41完成，周期33,534,239/33,671,271、IPC0.225242982/0.224326311；相对自身37,353,941 baseline减少10.225700%/9.858853%，加速1.113905/1.109371倍。退休7,553,352条、PIM532,224条，使用自身MPKI分母和同预热baseline。对应Oracle有效miss与独立PIM walk归零、walk均值null，STLB条件有效PIM L1 MPKI1303.059489，自然tag与合并等待保留，不将null误报为零周期延迟。

前4层baseline/L1/STLB七单元各自齐全。本轮独立读取21个样本及3个全层参考的原始output/producer/result，连同冻结policy/plan/settings和汇总快照共76个小来源文件，验证SHA、计数守恒、语义输入合同及同布局配对。按represented_instructions/instructions的精确有理数扩展，七单元系数1/1/8/9/9/1/1，代表128,436,313条退休指令、6,904,576条PIM指令；先求加权计数和，再算比率，不平均速度比或walk均值。计算与collector汇总一致。

| 前4层条件 | 加权周期 | 完整参考周期 | 周期误差 | 加权周期减少 | 收益误差（百分点） |
|---|---:|---:|---:|---:|---:|
| baseline | 448,831,165 | 448,658,956 | +0.038383% | — | — |
| PIM L1 | 405,935,007 | 406,006,104 | −0.017511% | 9.557304% | +0.050561 |
| PIM STLB | 407,009,002 | 407,091,646 | −0.020301% | 9.318017% | +0.053227 |

两Oracle周期≤2%、收益误差及方向门槛通过。冻结收益公式abs(sample-full)≤min(0.005,max(0.0005,0.2×abs(full)))在两Oracle上的上限均为0.5个百分点；不能将微小预取效应对应的0.05个百分点上限用于Oracle。前4层baseline的周期/MPKI/walk校准通过继续成立。前1层pc_role_stride的收益误差+0.095927个百分点和中性分类失败仍保留，不被本次通过覆盖。最后前4层预取尚未齐，不提前算其收益、排序或宣布7B全部校准通过；不为通过门槛改变预热、选样、输入或阈值。

新增两项及配对baseline共30个小文件SHA、596份资源和6个旧子进程身份复核通过；最低MemAvailable41.579605GiB、最高RSS＋RAM3.581806GiB、RAM310.565031MiB、swap0。20:30实际resume_controller完整命令/start_ticks/PGID/SID匹配，输入CPU2、单模拟器CPU6，服务memory.swap.max/current均0且无OOM。Windows唯一collector PID13376完整命令与StartTime 2026-11-01T03:41:00.9984433Z匹配。原控制器20:28:41自动接续最后预取，现场输入扫描230,000,001至235,000,001，当时尚未发出窗口指令；无运行故障、并发collect_once、控制器重启或重跑。

来源：[运行审计](../../reports/stage541-layer-sampling/milestones/qwen7b-head-tail-w4-oracles-20261101-2030.json)、[现场](../../reports/stage541-layer-sampling/milestones/resume-live-20261101T123008Z.json)、[独立加权审计](../../reports/stage541-layer-sampling/milestones/qwen7b-w4-oracle-calibration-20261101-2030.json)、POLICY/plan/settings及各case小文件。binary SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、转换器SHA 963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493、规范化计划SHA bc18533e57818e8550efa8a3f43c800d1e1fd808f3ddce74a8e5d1eff2d2cc51未变；其余来源SHA保存在审计中。本轮没有扫描/复制/hash大trace或GGUF。

源码、配置、原全层1+1 decode、full_pages/2组/96周期/128B、布局、Oracle、预热/测量窗口和门槛不变，旧结果仅与自身同输入布局baseline比较。RSS＋RAM<8GiB、MemAvailable≥32GiB、AS12GiB、swap0、RAM<512MiB、单缓存<384MiB、本地新trace<8GiB、服务器新增持久文件0、case12h/准备6h及72h累计预算不变；计旧89896秒和当前03:40:04Z以来实际运行（含归档等待），未重新起算。Stage542的176项和既有6项收益误差失败保留，不重启；不扩模型、窗口、选层或硬件，不外推到长上下文和超大模型。

本地起始HEAD b6bf8b2524722029dd8f1c3653ec6ce506c62ffa，分支codex/pim-vecmat-20261028。20:30远端预检遇到10秒低速超时，上一轮推送中断的接收状态仍未核验；本地记录保留。仅暂存本轮小文件与日志条目，普通push并核验，不force、不混入其他工作区或CHANGELOG的8行改动；失败如实标注本地已保存、GitHub未同步。发布回执为milestones/publication-w4-oracle-calibration-20261101.json。

待办：最后1项、完整前1/4层误差与收益排序、最终本地/GitHub同步和实际无残留核验；全部条件完成后才删除监测。已有校准失败进入最终报告，不触发盲目重跑。

20:33发布补记：本轮24个任务文件已本地提交36eb2c6da2d000624cb6fa96fb5601e3d15a73a5，18个原始Git blob与来源SHA一致。普通push和独立ls-remote均因github.com:443连接失败退出128，分别等待21068/21089ms；**本地已保存、GitHub未同步**，回执保留原始错误，不声称远端已接收。仅追加本日志和发布回执的本地提交，下轮继续普通同步；队列与collector不受影响。
