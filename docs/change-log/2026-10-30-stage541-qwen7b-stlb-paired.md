# 2026-10-30：Stage541完成7B完整STLB Oracle配对

按用户已授权的夜间接续，08:21轮次核验新增Qwen2.5-7B完整28层STLB Oracle。正式63/120、gate2/2；1.7B原60项校准已完成，7B现在有完整baseline/L1/STLB三项。CASE_VALIDATED为2026-10-29T23:49:50Z，即北京时间10月30日07:49:50；result.time为本case开始时间，不能当结束时间。控制器随后自动启动完整pc_role_stride，未重启或重跑。

## 配对结果

同轮baseline为448,658,956周期，STLB为407,091,646周期，退休均128,436,313条，其中PIM6,904,576条。周期减少`1−407091646/448658956=9.264789980%`；加速比和IPC比`448658956/407091646=1.102107991`，IPC由0.286267133变为0.315497295。同轮L1为406,006,104周期，收益9.506743%，比STLB多0.241953个百分点。只用本模型本轮baseline，未混用Stage535/536/540或1.7B。

PIM L1自然／有效MPKI由1050.523718变为1035.824565；有效STLB MPKI由26.902143降为0，自然STLB tag MPKI为998.722160。MPKI分母都是全部测量退休指令，一条PIM可访问多页，不能按单地址CPU miss口径直接比较。独立PIM walk由3,455,212变为0，平均延迟由57.890152周期变为null。合并等待仍有3,847,852次，但最终walk路径合并为0，不能把这些等待当作walk发起。

自然tag来自Oracle自身有限TLB的状态，不能当独立baseline影子计数；Oracle改变填充和资源时序，自然tag高不意味着实际walk高。CPU翻译保持正常机制，仍有8,345次独立walk；有效L1 miss由1,093,306变为1,114,910，CPU状态没有固定不变。整个decode的周期响应包含共享状态和间接干扰，不能将9.264790%全部写成直接PIM page-walk关键路径开销。

## 输入、版本与验收

输入仍为Stage536已有7B全28层、BF16/F32 KV、context256、单应用线程、1预热＋1测量decode。全流259,831,602条，测量[131395289,259831602)，全局3,460,895个4KiB数据页。语义输入身份`9fb9cecbf77af1dd00b8c462afc2289ece94bbee68171831945328e44917f471`在三项完整配对相同；它由冻结转换器、源stat、语义header、VM、范围和计数组成，不是事后独立指令体hash。原整流SHA保留，不扫描/hash历史大trace或GGUF。

模拟器SHA `a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe`，MMU SHA `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`，布局SHA `4df1f08b66c4b5c647f7e5401175e558d9ec47a73d02b420df575274c407133f`。STLB配置SHA `7e6d63db0c82b7d82fc9748efda01e2edd451232f4ea70b3d67663dd66019105`；相对baseline只改变pim_perfect_stlb与tlb_oracle_normal_lookup。

output SHA `aab452224cf9df81f85a54736586b5f7bef92f5b49b8ec55b0ce039fdc697524`，producer SHA `ab16009fa0a86dd32cb353d9c26256c619f270167887f203e42ae58499a4fb50`。服务器10个新case小文件SHA/字节与本地一致，再次从原始output独立运行校验器、核对result计数，配对输入/布局/退休/PIM/翻译请求一致。没有运行collect_once或写入助手正在维护的validation文件。

测量翻译请求/响应249,269,718（PIM227,851,008＋CPU21,418,710），data请求/响应24,889,134。计算662,839,296=96×PIM周期，返回883,785,728=128×PIM字节，两组各完成3,452,288条；这些累计服务量不等于程序关键路径周期。前后完整范围、cycle partition、计数守恒、零退出码和子进程回收通过。

1,679份资源样本通过，MemAvailable最低42.256340GiB，RSS加RAM最高2.604242GiB，RAM最高35.373923MiB，单进程地址空间最高2.529789GiB，swap全0。宿主回放8,422.333996秒含预热，不作为模拟硬件执行时间。本轮没有新失败，历史收集器语义SHA误报和一次PermissionError继续保留。

## 当前队列与边界

08:21:27现场核验controller、pc_role_stride producer/simulator的完整命令、启动ticks、PGID/SID均匹配，绑定CPU2/6；生产者扫描至46,000,001条，日志序号持续增长，当前资源在限额内。STLB旧两个进程/proc均不存在。Windows收集器PID32728、UTC启动时间2026-10-29T11:03:27.1377257Z和完整命令与launch-v2匹配，未重启；现场记录保存为milestones/20261030-0821-live.json。

配对整数、资源极值、原始来源和冻结检查点见milestones/qwen7b-full-stlb-20261030-0821.json。collector继续推进实时CHECKPOINT；本次Git检查点冻结正式63项。7B完整预取器和56样本尚未完成，不发布7B采样误差；32B/72B/405B仍仅有选层规则，无新时序实验。不改参数、窗口、布局、预热阈值或PIM数据/PTE共享流量抽象，不恢复旧Stage536/539。

只提交本轮小文件、报告、日志和CHANGELOG自己的索引段落，不包含PPT/源码等其他工作区改动。GitHub分支读取已恢复并确认远端408a096为本地祖先，拟普通push包含本轮以及此前已授权但网络失败留在本地的科学报告提交；只有推送及远端核验成功才称已同步。

发布补记：结果提交`1d87e0f07617827aff03123b910e5465fa326718`已普通push，独立ls-remote返回同一提交。其祖先包含科学报告`dee199a`与失败记录`bbee817`，这两项也已补同步。回执为`reports/stage541-layer-sampling/milestones/publication-restored-20261030-0821.json`。旧失败证据保留，不再将其当作当前未同步状态。
