# 2026-10-29：Stage541第19层配对齐全与阶段结果答复

用户询问目前实验结果。继续读取已授权队列的小型证据，23:28:49北京时间冻结44/120项正式结果、2/2 gate；新增第19层前4层连续预热的baseline、PIM L1、PIM STLB、pc_role_stride四项。未改代码、窗口、选层、硬件、布局或资源限额，未启动新任务或重跑。

输入仍为Stage536 SmolLM2-1.7B完整24层1+1 decode混合trace，BF16/F32 KV、context256、单应用线程、列主序full_pages。模拟器SHA `a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe`、MMU SHA `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`、布局SHA `29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`保持不变。2组、96周期计算、128B返回、既有PIM数据/PTE共享流量抽象不变。

| 第19层前4层预热 | 周期 | 相对自身baseline周期减少 | 加速比 |
|---|---:|---:|---:|
| baseline | 6,686,234 | 0 | 1 |
| PIM L1 Oracle | 6,215,547 | 7.039642944% | 1.075727366× |
| PIM STLB Oracle | 6,234,021 | 6.763343909% | 1.072539537× |
| pc_role_stride | 6,575,664 | 1.653696236% | 1.016815032× |

周期减少=1−C_case/C_baseline；speedup=C_baseline/C_case。与前1层预热相比，三种收益分别变化−0.047696705/−0.025131299/−0.053799388个百分点，保留这些下降，不调整定义。baseline的L1/STLB MPKI为686.946134/16.017901，独立walk32,772、均值63.354998周期；stride的STLB MPKI15.651325、walk31,565、均值47.532393周期。MPKI分母是全部测量退休指令，平均walk延迟不等于CPU停顿；Oracle对应有效miss和独立walk为0，walk均值null。

四项原始result/output/producer/config SHA、源清单、语义输入合同、布局和计数守恒复核通过。新派生数和result SHA保存在 `reports/stage541-layer-sampling/milestones/layer-019-w4-20261029-2328.json`，原始文件在对应 `evidence/runs/smollm17-layer-019-w4-*`。各项2,045,961条退休、65,536条PIM；仍不是超大模型或稳态实验。完整1.7B参考四项已齐，完整decode的L1/STLB/stride周期收益仍为7.14284475%/6.50711539%/1.49110612%。不能把局部层收益直接平均或将旧Stage540窗口当完整7B参考。

264份资源样本全部通过，最低MemAvailable43.746613GiB、最高RSS加RAM1.058291GiB、最高RAM目录115.967168MiB、最高进程地址空间1.005074GiB，进程swap全0。23:28:24只读SSH核验控制器及当前输入生产者/模拟器完整命令、start_ticks、PGID/SID均匹配，第24层前1层baseline正在运行，producer扫描序号由99,000,001增至100,000,001。Windows收集助手PID32728的完整命令与UTC启动ticks匹配。没有并发collect_once、读取密钥、扫描/hash历史大输入或操作其他项目。

七单元尚未齐全，validation加权估计0组；7B完整参考及采样仍待接续，32B/72B/405B没有新时序结果。下一步由原控制器继续第24层、输出部分及7B，完成后才评价采样周期/MPKI/walk延迟/优化收益误差。保留负收益、历史失败和全流SHA的语义边界。

本轮仅提交上述四项小型证据、44项冻结元数据、报告和日志；实时收集继续更新工作区。上一轮提交 `698a1accad0121208790e9570ca99e262aab75f2` 已经远端核验；本轮按授权普通commit/push并核验，不提交其他项目改动、大trace或凭据。
