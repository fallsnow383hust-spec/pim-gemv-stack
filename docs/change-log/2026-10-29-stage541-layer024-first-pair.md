# 2026-10-29：Stage541末层前1层预热配对完成

按已授权夜间队列继续统一整层采样校准。23:35后冻结48/120项正式、2/2 gate；本次新增SmolLM2-1.7B第24层前1层连续预热的baseline、PIM L1、PIM STLB与pc_role_stride四项。至此五个选中层的前1层预热对照均齐，仍缺末层前4层预热及输出单元，不发布整体加权估计。未改代码、硬件、选层、窗口、资源或实验定义，未重跑。

来源仍为Stage536完整24层1+1 decode混合捕获、BF16/F32 KV、context256、单应用线程、列主序full_pages。模拟器SHA `a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe`、MMU SHA `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`、布局SHA `29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`不变。2组、96周期计算、128B返回及PIM数据/PTE共享流量抽象不变。

| 第24层前1层预热 | 周期 | 周期减少 | 加速比 |
|---|---:|---:|---:|
| baseline | 6,729,813 | 0 | 1 |
| PIM L1 Oracle | 6,311,256 | 6.219444730% | 1.066319129× |
| PIM STLB Oracle | 6,342,324 | 5.757797431% | 1.061095743× |
| pc_role_stride | 6,623,320 | 1.582406525% | 1.016078492× |

仅与同单元同预热baseline配对，周期减少=1−C_case/C_baseline，speedup反向相除。本单元测量2,049,127条退休指令，不能套用中间层的2,045,961作MPKI分母。PIM指令65,536，PIM/CPU翻译2,172,672/536,063，计算与128B返回守恒。baseline L1/STLB MPKI为682.134880/15.993152，独立walk32,772、均值63.551202周期；stride为688.515646/15.631535、31,574、47.778584周期。Oracle对应有效miss及walk为0、均值null，保留自然tag miss。

stride发出1,868，timely457、late741、redundant659、fault4、resident7，分类守恒。原始计数、来源SHA、配置、输入合同、布局、ROI复核通过；整流SHA仍受输出路径影响，语义合同不称独立指令体hash。派生指标及result SHA存 `reports/stage541-layer-sampling/milestones/layer-024-w1-20261029-2335.json`，原始文件在对应evidence/runs目录；7B及32B/72B/405B不外推。

99份资源样本（26/23/24/26）全部通过：最低MemAvailable43.748314GiB、最高RSS加RAM0.998768GiB、最高RAM目录117.180184MiB，swap全0，地址空间等限制通过。无新失败或修复。第24层新trace94,689,717B，SHA `44e5c8c2d00fb09559002c0c47590d034d28efea425f667040bb7fd35a9db950`；本地收集器已SHA校验并ack，本次仅核对小型request/receipt/producer与stat。六份新trace共599,151,694B，低于8GiB预算，不进入Git，未hash历史大输入。

23:36:13只读现场核验控制器、当前producer/simulator完整命令、start_ticks、PGID/SID均匹配，已自动进入第24层前4层baseline。producer日志扫描序号由60,000,001前进至92,000,001；系统MemAvailable47,077,388,288B、RSS949,850,112B、RAM123,332,507B，swap0。Windows收集助手PID32728的命令与UTC启动ticks匹配，未并发收集或启动第二控制器。现场保存于 `milestones/20261029-2336-live.json`。

48项元数据按一致快照暂存，工作区继续由收集器实时更新。下一步原队列完成末层前4层、输出单元及7B；七单元齐全才按冻结权重汇总周期和整数计数，保留未达标与负收益。只提交本轮小型证据、报告和日志；上一轮`fa1dedb63335017999b91ac840670ab5e1311f47`已远端核验，本轮普通commit/push并核验，不带其他未提交改动。
