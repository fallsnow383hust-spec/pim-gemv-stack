# 2026-10-30：Stage541完成7B完整baseline

继续已授权的统一整层采样校准。03:35:18北京时间冻结正式61/120项、gate2/2，新增Qwen2.5-7B完整28层baseline；1.7B此前60项结论与边界不变。服务器events记录7B baseline于00:30:13开始、03:14:06验收，随后立即自动接续同模型L1 Oracle。result.time对应开始时刻，完成时刻以CASE_VALIDATED事件为准，不能混淆。

没有修改代码、配置、预热/测量窗口、地址模型、页布局、资源限额或队列定义，没有重跑。7B仍为既有全层BF16/F32 KV、context256、单应用线程、1个预热＋1个测量decode token的CPU/PIM混合trace，完整页面翻译；PIM计算保持既有黑盒。

## 新baseline结果

| 指标 | 7B完整测量窗口 |
|---|---:|
| 测量周期 | 448,658,956 |
| 退休指令（CPU＋PIM） | 128,436,313 |
| PIM指令 | 6,904,576 |
| IPC | 0.286267133 |
| PIM/CPU翻译请求 | 227,851,008 / 21,418,710 |
| PIM L1自然tag/effective miss MPKI | 1050.523718 / 1050.523718 |
| PIM STLB自然tag/effective miss MPKI | 26.902143 / 26.902143 |
| 独立PIM demand walk | 3,455,212 |
| 独立walk周期总和 | 200,022,748 |
| 平均独立walk延迟 | 57.890152周期 |
| 合并等待 / 其中walk路径等待 | 9,034,706 / 4,641,717 |

IPC=退休指令/周期；MPKI=对应miss数/128,436,313×1000；walk均值=200,022,748/3,455,212。自然tag miss与effective miss在本baseline相同，Oracle时不能混用。合并等待不是新增独立walk，也不能把walk累计周期当作CPU停顿。PIM每条指令涉及多页翻译，L1 MPKI大于1000并非百分比越界，不与Xeon退休load/store事件直接同口径比较。

独立语义审计确认，全部merged按ASID＋4KiB页合并后，最终路径也可能是STLB等非walk路径；其中4,392,989次属于非walk最终路径，不能把9,034,706次全称为等待walk。walk路径请求共8,096,929=3,455,212个独立walk＋4,641,717个合并等待。平均walk计时从取得walker并设置walk_started算到翻译操作完成，不包括此前所有L1/STLB及资源排队，也不等于各合并请求自己的等待时间。

当前只完成7B baseline，L1/STLB/预取器尚无完整配对结果，不能计算其优化收益或采样误差；不能拿1.7B、Stage536旧地址模型或Stage540短窗口baseline作分母，也不能仅由MPKI认定关键路径瓶颈。该输入是1+1短decode，不称稳态或完整生成会话。

## 来源、版本与验收

来源为Stage536保存的全28层混合捕获，源stat身份在producer中保留；本轮流式回放，没有重新hash历史大trace或GGUF，也没有落盘新的完整trace。全流259,831,602条；warm CPU/PIM为124,490,713/6,904,576，测量CPU/PIM为121,531,737/6,904,576。入口ROI为[131395289,259831602)，没有截断层。完整输入来源及语义清单沿用冻结plan，不能把输出路径相关整流SHA叫独立指令体hash。

模拟器SHA `a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe`，MMU SHA `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`；7B布局SHA `4df1f08b66c4b5c647f7e5401175e558d9ec47a73d02b420df575274c407133f`，baseline配置SHA `e6e69be0bdc67b17f1f74cf0ca1eb4caf08ca58e857623a095a43f4524c24226`。2组、96周期计算、128B返回及现有PIM数据/PTE共享流量抽象不变。该布局属于本轮7B，不能替换为1.7B布局来做性能配对。

服务器10个小文件SHA/字节数与本地副本逐项一致，result内output/producer/config SHA复核通过。result SHA `c223842ef90b397cb69a5aa777377bee812feaf318b4d2e52d32f8fb86cd6f4e`，output SHA `c94aefa96fb4a3133cc2ad616c5372fba8419bb0e2ddd6b47d451adf73ee88d0`。原始指标、公式与时间语义见`reports/stage541-layer-sampling/milestones/qwen7b-full-baseline-20261030-0335.json`，原始文件在`evidence/runs/qwen7b-full-baseline/`。

该case记录wall为9,833.191476秒（约2小时43分53秒），包含预热及测量的整个回放进程，不是模型真机decode时间。进程返回码均0，服务器已回收子进程，现场也确认原producer/simulator均不存在。资源逐次记录共1,960份，保留供独立复核，不将模拟器宿主wall冒充模拟硬件周期。

独立审计全部1,960份资源记录通过：MemAvailable最低39.630806GiB、RSS加RAM最高2.602400GiB、RAM最高33.364859MiB、单进程VmSize最高2.529789GiB、swap全0。原始翻译请求/响应均249,269,718，数据请求/响应均24,889,134；计算服务662,839,296=96×PIM周期，返回883,785,728=128×PIM字节，两组各完成3,452,288条，全部守恒。这些并行服务总量不能相加当程序周期。全局3,460,895个4KiB数据页清单、布局及完整28层合同匹配；不增加旧模型输入的数值认证。

## 接续与记录

03:36:53现场核验当前控制器及7B L1的完整命令、start_ticks、PGID/SID一致，CPU绑定分别为producer CPU2、simulator CPU6；输入扫描由37,000,001前进至45,000,001。当前MemAvailable45,575,217,152B、RSS2,512,375,808B、RAM35,538,207B、swap0，满足原边界。Windows助手PID32728命令与UTC启动ticks匹配，未并发collect_once或重启。现场证据见`milestones/20261030-0337-live.json`。此前一次本地访问错误保留，没有新的持续收集故障。

原队列继续7B L1/STLB/stride完整参考及56项样本；不启动32B/72B/405B或修改选层。Git检查点与validation固定61项，实时工作区继续自动更新。只提交本轮小文件、报告和日志，普通commit/push并核验；上轮日志已同步到57ca1c6，保留历史网络失败证据，不提交大trace或其他工作区改动。
