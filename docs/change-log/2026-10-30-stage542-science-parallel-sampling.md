# 2026-10-30：重新建立科学采样对照，并行运行四负载

用户指出刚才科学汇报没有覆盖这次采样实验，并要求利用多个物理核同时运行workload。核查后的更正：刚才16项是10月29日使用full_pages硬件回放scientific-stage517-v3旧真实捕获，确实不是更大矩阵的新采集，也不是完整/采样校准。原结果有效、历史保留，不能用它代替本轮待做校准。本轮新建Stage542，以有完整真实捕获的科学条件建立新完整参考与采样误差；万阶矩阵采集/外推仍未完成。

## 调度及实验定义

现场/proc和/sys确认28物理核、56逻辑CPU；旧科学队列单worker是脚本保守调度，而非硬件或模拟器必须串行。本次科学4个模拟器CPU4/5/7/8、4输入CPU9/10/11/12，均不同物理核，避开Stage541 CPU2/6与Virtuoso CPU14/15及SMT伙伴。独立单核模拟实例并行，不把被模拟应用改成多核。当前主LLM控制器不变。

ATAX/BiCG2048×3072、GESUMMV2048²/4096²各重跑完整8+32的baseline/L1/STLB/pc_role_stride，并固定第1/6/16/26/32个测量迭代、前1/4轮连续历史，做同样四配置。每条件4＋5×2×4=44，合计176正式和4入口gate。全部gate通过才同时放行四个完整baseline，各workload内自动接续。第一轮含ROI额外3条控制指令，迭代间控制及末尾代码只计一次；分段权重以完整指令量预先确定。

输入保持真实PC、VA、寄存器/内存依赖、CPU代码、所有矩阵输出和全局页清单；只在线重定位event_seq并限制measurement范围，增加一条不退休前瞻。新流运行时SHA直接配对，不保存大trace、不重新hash旧输入。源trace在10月初捕获，复用已验收数值与SHA、当前size/mtime/inode/device合同；不是重新获取了新大矩阵trace。

## 代码、版本、验收

新增experiments/stage542-science-sampling：policy.py冻结整轮分段与权重；stream_mixed.py在线保真切片；controller.py四队列全局资源守护/失败保留；manage.py有界部署及只读批量导出/独立验收；validate_case.py复制冻结原校验器；test_sampling.py验证真实四合同覆盖、字段保真与损坏序号拒绝。

模拟器沿用Stage541流式版SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，MMU 2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2，full_pages、2组、96周期计算、128B返回及既有共享流量抽象不变。所有source/settings/layout SHA见reports/stage542-science-sampling/launch.json；来源合同/旧完整物理布局保存在prepared。收益仅用各条件本轮完整或样本自己的baseline。

3项本地测试通过。服务器08:48:36启动，控制器实际PID2495037/start_ticks153212040/PGID=SID=2495037已核验。4入口gate均通过：ATAX654,989、BiCG689,209、GESUMMV2048为464,804、4096为1,834,439测量周期；完整measurement对象和whole cycles与旧同输入/布局串行结果完全相等。这验证入口和宿主并行对这四短gate的等价性，不是新正式性能结论。

08:51现场8个输入/模拟进程命令、启动ticks、PGID/SID和CPU绑定均匹配，四个完整baseline同时推进，输入序号约200万～300万。08:52独立验收仍为4gate、0正式；50份全局资源记录通过，MemAvailable最低42.224251GiB、科学RSS＋RAM最高0.253246GiB、与Stage541合计最高2.628420GiB、swap0。当前没有新失败；后续负收益照实保留。

资源沿用科学RSS＋RAM2GiB、合计8GiB、系统余量32GiB、AS4GiB、RAM文件128MiB、零进程swap和无服务器持久新增；没有提高上限。每gate15分钟、正式2小时、队列36小时。controller统一计费四个worker和主任务，避免按worker重复使用整个预算。部署后只改本地manage的批量只读导出及资源复核，没有修改正在运行服务器脚本。

## 自动接续、结论边界和同步

现有自动监测stage541已通过工具更新为Stage541/542共同监测，保留30分钟/安静轮询偏好；176项有限队列由服务器自己推进，没有另启动本地常驻collector。后续按MONITOR执行一次manage collect，不能与另一个collect并发。只有两个队列均完成/安全终止且验收同步后才结束监测。原主任务仍63正式＋2gate、7B完整pc_role_stride运行，本轮未动它的队列。

当前不能发布科学采样代表性、大矩阵性能、LATPC硬件复现或稳态结论。当前真实科学矩阵维持2048/4096，这是扩大前的校准参照；更大尺寸需新采并保留全工作集。采样误差阈值、CPU/PIM计数口径、Oracle自然tag/effective和共享TLB状态边界沿用报告说明。只提交本次代码/计划/小证据/日志及自己的CHANGELOG段落，普通commit/push，失败明确记录，禁止带入PPT及旧源码未提交改动。

08:55:50发布前追加验收：正式3/176，GESUMMV2048/ATAX/BiCG新完整baseline为14,823,644/21,006,353/22,061,097周期，退休5,383,939/7,433,187/8,792,707条，原始output/result/producer/config SHA与独立计数验证通过。同定义旧完整参考数值相等，未把旧结果直接复制成新result；这三项已自动接续L1，4096仍执行完整baseline。资源88份全部通过，科学最高0.254854GiB，合计最高2.629924GiB；尚无优化配对或采样误差。新小文件与运行身份继续由CHECKPOINT/validation/manifest保存。
