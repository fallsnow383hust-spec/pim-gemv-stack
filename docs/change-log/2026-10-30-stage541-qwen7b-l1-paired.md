# 2026-10-30：Stage541完成7B完整L1 Oracle配对

继续用户授权的夜间统一整层采样校准。05:34:55北京时间冻结正式62/120项、gate2/2，新增Qwen2.5-7B完整28层L1 Oracle。服务器CASE_VALIDATED记录05:29:27完成，随后自动开始同模型STLB Oracle；result.time为03:14:06开始时间，不能当作完成时间。

没有修改实验代码、硬件参数、布局、地址模型、资源上限或预热/测量窗口，没有重启或重跑。此前7B完整baseline现在可与本次L1配对；1.7B、Stage536旧地址模型与Stage540局部窗口不能替代其分母。既有1.7B校准结论不变，旧“7B暂无Oracle配对”表述按当时状态保留，本条追加更新。

## 配对结果与计算

| 指标 | 7B完整baseline | 7B完整PIM L1 Oracle |
|---|---:|---:|
| 测量周期 | 448,658,956 | 406,006,104 |
| 退休CPU＋PIM指令 | 128,436,313 | 128,436,313 |
| PIM指令 | 6,904,576 | 6,904,576 |
| IPC | 0.286267133 | 0.316340843 |
| PIM自然L1 tag miss | 134,925,393 | 220,974,960 |
| PIM自然L1 tag miss MPKI | 1050.523718 | 1720.502207 |
| PIM有效L1 miss MPKI | 1050.523718 | 0 |
| PIM自然／有效STLB miss MPKI | 26.902143 | 0 |
| 独立PIM walk | 3,455,212 | 0 |
| 独立PIM walk周期总和 | 200,022,748 | 0 |
| 平均独立PIM walk延迟 | 57.890152周期 | null（无walk） |
| 合并等待／最终walk路径合并 | 9,034,706／4,641,717 | 0／0 |

周期减少`1−406006104/448658956=9.506742578%`，节约42,652,852模拟周期；加速比`448658956/406006104=1.105054706`。两臂退休数相同，IPC加速比也为1.105054706，IPC提高10.505471%，不能与周期减少百分比混写。MPKI均用全部128,436,313条测量退休指令作分母，每条PIM有多个页翻译请求，因此MPKI可以超过1000。

本对照只强制PIM L1命中，仍保留命中服务、前端提交及其他资源时序。CPU没有被设为Oracle，L1实验仍有8,346次独立CPU walk。源码核对：probe先真实查cache.find，再由perfect_entry为PIM缺失补出命中；L1Probe随即finish而不insert，不经过通常STLB/walk填充。因此PIM权重翻译不再回填该普通TLB。PIM自然tag表示Oracle运行状态下的真实查表观察，effective表示Oracle之后实际采用的路径；两种执行的TLB填充/时序不同，不能把自然tag增多当作实际翻译退化，或称为不受干预的反事实baseline计数。无walk时均值未定义，保留null；累计walk周期不等于关键路径CPU停顿。

这证明当前完整28层1+1混合decode在固定模型下对PIM理想L1有约9.51%的周期响应。它不是实际硬件改进已实现的收益，不是全部CPU/PIM理想翻译，也不是长窗口稳态或超大模型的结论。PIM数据与PTE共享争用、行缓冲/向量复用和返回与CPU DRAM总线争用仍沿用原抽象。本轮7B尚未完成STLB、预取器和采样误差对照。

## 同轮源码复核补充：共享TLB状态边界

CPU保持正常翻译机制，不代表它的TLB状态与baseline相同。原始计数中CPU有效L1 miss从1,093,306降至69,947，独立walk从16,969降至8,346；PIM强制命中不回填有限TLB，减少了PIM权重映射的填充/替换干扰，时序与下层流量也随之改变。因此9.506743%是当前Oracle整体干预的周期响应，包含间接共享干扰变化；不能将它全部写成“只移除PIM walk延迟而CPU状态完全固定”的收益。这里没有修改Oracle实现或重跑，只补充准确解释。

版本链核对：冻结源码`reports/stage537-scale-pilot/local-final-source-check-r2/native/mmu/mmu.cc`的SHA为`ddcb3d17deaa1536edca1b1197f3f024c8a44cc2aa32a0439faf0cf8fe93eebe`。401行perfect_entry为功能性翻译；437/441行限定PIM Oracle并先查真实tag；499行L1命中直接完成；527/560行是普通STLB/walk填充路径。计数定义见同冻结目录的`native/champsim_stage3/translation_accounting.h:35`。Stage541的`evidence/build-runs/link-reader/result.json`记录复用既有MMU object，两个case二进制SHA相同。自然tag观察不是额外维护的baseline影子TLB。

## 输入、版本与验收证据

输入仍为Stage536既有7B BF16/F32 KV、context256、单应用线程、全28层、1预热＋1测量decode的CPU/PIM混合trace。全流259,831,602条，ROI为[131395289,259831602)，测量PIM6,904,576条；全局3,460,895个4KiB数据页。同源stat、冻结转换器、完整语义header/VM/ROI/计数构成的语义输入身份两臂均为`9fb9cecbf77af1dd00b8c462afc2289ece94bbee68171831945328e44917f471`。这是输入合同，不是独立指令体hash；含producer_result路径的整流SHA差异保留。

模拟器SHA `a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe`，MMU SHA `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`，布局SHA `4df1f08b66c4b5c647f7e5401175e558d9ec47a73d02b420df575274c407133f`。新配置SHA `62797373cf3225924124c2312f87c2b81523e6fa6ad67bb8a73754837950e75c`；配置对照只变化pim_perfect_l1及其自然查表观测开关tlb_oracle_normal_lookup。

新result SHA `364e764d79cf7c7b274fee6673efbba5c89403aa48f2623b04de081193f7b800`，output SHA `9549f94040fb8ccf41eccabd96e2b4a2eedd2fed9702fe9ae65aecad77d38c04`，producer SHA `3529a6852707321ead9cfc6cde45bd7bdb4b7004b4f318d64583f34f4eab7a25`。远端10个小文件SHA/大小与本地一致，冻结manifest与result内SHA通过独立核对；不扫描/hash历史大GGUF或trace。

原始计数重算：测量翻译请求/响应均249,269,718（PIM227,851,008＋CPU21,418,710），data请求/响应均24,889,134；计算服务662,839,296=96×PIM周期，返回883,785,728=128×PIM字节，两组各完成3,452,288条。服务计数是并行执行总量，不能相加当程序周期。全流和测量计数守恒、进程返回码0、子进程回收均通过。

1,619份资源样本全部通过：MemAvailable最低42.200481GiB，RSS加RAM最高2.603207GiB，RAM最高34.363835MiB，单进程地址空间最高2.529789GiB，swap全0。该回放宿主wall8,121.318169秒含预热，不是真机模型token时间。

可复核原始文件位于`reports/stage541-layer-sampling/evidence/runs/qwen7b-full-pim_l1/`；配对整数、公式、派生结果和资源极值位于`milestones/qwen7b-full-l1-20261030-0535.json`；服务器现场SHA及进程核验位于`milestones/20261030-0537-live.json`。原资源逐次记录本地保留，Git记录其来源哈希；不提交大trace。

## 自动接续与待办

05:36:23现场核验控制器、STLB producer/simulator完整命令、start_ticks、PGID/SID均匹配，绑定CPU2/6；原L1两个进程确已退出。STLB输入扫描至14,000,001，当前MemAvailable45,600,395,264B、RSS2,512,433,152B、RAM36,506,158B，swap0。Windows助手启动时间与命令匹配，未并发collect_once或重启；历史一次访问错误保留，没有新增错误。

原队列继续STLB、步长预取器完整参考及7B的56项样本；不启动32B/72B/405B、不改选层或阈值。Git发布检查点固定62项，实时本地检查点继续更新。只暂存本轮报告、日志和小文件，普通commit/push并核验远端；不包含工作区其他未提交改动。

首次普通push提交b1f0e48时连接被重置，失败证据保存在`milestones/publication-attempt-20261030-0535-reset.json`，未据此宣称远端同步。补充源码解释后继续普通重试，最终同步状态以远端核验及`publication-20261030-0535.json`回执为准；不修改凭据或force push。

第二次普通push提交ac69e74再次失败：`Failed to connect to github.com port 443 after 21122 ms: Could not connect to server`。截至本轮收尾为“本地已保存、GitHub未确认同步”；完整回执已保存，后续监测普通重试。服务器STLB队列及本地收集不受影响，未重启、扩容或更改凭据。

07:35轮次补记：普通push已补同步到`8aaf677d9a33aa5769526115abb6329df11a73cf`，随后ls-remote返回同一提交，确认7B L1验收、共享TLB解释及此前失败日志已到GitHub。恢复回执为`milestones/publication-restored-20261030-0735.json`；失败证据保留。07:35:52现场STLB仍正常运行，扫描至235,000,001条，正式仍62/120；未重跑或改参数。
