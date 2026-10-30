# 2026-10-30：Stage542首批完整Oracle配对验收

按用户已授权的科学并行与夜间接续，本轮只读收集一次Stage542，不重复prepare/deploy，不改变任何正在运行的控制器、模拟器或实验定义。09:02:56冻结正式7/176、gate4/4；比上一提交新增ATAX、BiCG、GESUMMV2048完整L1和GESUMMV2048完整STLB四项。全部来自已有scientific-stage517-v3真实混合捕获的新回放，完整8+32迭代；不是扩大矩阵后的新采集。完整采样单元尚未齐全，尚无采样误差结论。

## 配对与来源

ATAX baseline/L1为21,006,353/20,800,157周期，周期减少0.981589%、加速及IPC比1.009913×；BiCG为22,061,097/21,939,169，0.552683%、1.005558×；GESUMMV2048 baseline/L1/STLB为14,823,644/14,514,354/14,569,709，L1收益2.086464%、1.021309×，STLB收益1.713040%、1.017429×。每项采用同负载本轮baseline，未借用旧轮次收益分母。

三负载测量退休分别7,433,187、8,792,707、5,383,939，PIM指令393,216、393,216、262,144；同一配对的退休、PIM、CPU/PIM翻译请求、完整流SHA、全局VM与layout一致。新流SHA分别aa586aa2014c00d6f5d45ed04dd3f617faca7c07d0f945b3bba87c4350264ea8、4dcaeadf119b55b60d5ada53539a36fd015f537ec556afaa10c3a7c56fc51fe6、65a266a69c0fad98df597396b250fc11de9d80b3a50c561e358a939370521440。它们来自运行时流校验，没有为了日志重新扫描/hash旧大trace。

模拟器仍为a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，MMU为2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；full_pages、2组、96周期计算和128B返回不变。源配置、布局及代码身份沿用launch.json；逐项result/config/output/producer的哈希保存在mirror-manifest和本次冻结milestone。

三项L1有效PIM L1 miss和独立walk清零；GESUMMV2048 STLB有效STLB miss及独立walk清零，207,328合并等待仍保留但不等于walk发起。自然tag和effective分列，Oracle自己的tag状态不是独立baseline影子状态；全部退休指令作MPKI分母。walk数为0的均值是null。CPU普通翻译没有干预，整个窗口周期变化不能等同于PIM walk的直接关键路径时间。

## 独立验收、现场与读取修正

manage.py collect独立从原始output/producer验证全范围、翻译与data守恒、计算及返回计数、原始metrics、输入/布局配对和资源。本轮额外复核36个新增小文件SHA，4case的producer/simulator退出码均0、all_children_reaped=true；8个旧子进程随后现场/proc确认不存在。173份资源记录全部通过：MemAvailable最低42.224251GiB，科学RSS加RAM最高0.257137GiB、和Stage541合计最高2.632362GiB，任务进程swap0。资源上限没有提高，没有新增服务器持久文件。

一次临时额外检查在stdin第12行AssertionError：将result.status错误写成passed，而冻结控制器使用validated。检查器按原schema纠正后通过；退出码、哈希和计数要求未放宽，未修改正式服务器代码、未重跑，错误和更正保存在milestones/20261030-0902-first-pairs.json。它不是模拟器验收失败。

09:04:41现场核验两个控制器及10个当前生产者/模拟器的完整命令、start_ticks、PGID/SID及affinity均匹配，生产者日志序号连续增加。科学：ATAX/BiCG STLB、GESUMMV2048 stride、GESUMMV4096 baseline并行；主Stage541：63正式＋2gate，7B完整stride推进到约106,000,001条输入。Windows收集助手PID32728、UTC启动时间2026-10-29T11:03:27.1377257Z和完整命令与launch-v2相同，未启动另一个collect_once。科学收集本轮只运行一次。

更新Stage541 MONITOR的结束条件以对应现有联合自动监测：LLM完成不意味着科学队列完成；两侧分别完成/安全终止并完成验收同步后才删除自动监测。这只是交接说明修正，不改变运行队列。现场小证据为reports/stage542-science-sampling/milestones/20261030-010438-live.json。

仍等待后续完整参考和5个样本单元，保留负收益，不改选样/预热/阈值。更大矩阵与32B/72B/405B时序尚未启动，本轮不外推。正常接续无需用户处理，不额外发送逐case进度通知。仅暂存本轮小证据、报告、监测说明、日志和CHANGELOG自己的索引，普通commit/push并核验远端。

首次同步前的ls-remote因GitHub链路连续20秒低于1000B/s而失败，保留此网络证据；本地验收不受影响。尚未据此声称同步成功，接下来只尝试普通push，并以实际返回及独立远端查询为准。47个暂存路径经范围复核，38个暂存原始证据blob与来源SHA一致，PPT/旧源码/主收集器实时改动未进入本次索引。

发布追加：本地结果提交`fe199bf`已完成，随后普通push返回`Failed to connect to github.com port 443 after 21083 ms: Could not connect to server`，退出码1。本轮**本地已保存、GitHub未同步**，失败回执在reports/stage542-science-sampling/milestones/publication-20261030-0902.json。后续只普通重试，不强推或据网络错误重跑实验；本轮仍按正常后台推进处理，无需用户介入。
