# 2026-10-28 · Stage539完整模型权重工作集与新full_pages对照

## 用户目标与纠正

用户明确指出“不能参考目前只有单个矩阵的情况，真实权重TLB working set不是一个量级”，并要求立即开始实验。此前Stage537/538的单矩阵地址/测量校准不代表完整模型；历史证据保留，不覆写成全模型结论。

本轮在`codex/pim-vecmat-20261028`、初始HEAD`e0319740d6f15194a2309e279c30652c723eb3cc`上新增独立Stage539工具和证据。未修改工作区既有未提交native源码、未下载权重、未恢复旧Stage536失败队列。

## 实现与行为变化

1. 新增全模型投影地址序列：按已固定官方配置展开Qwen2.5-32B、72B、Llama3.1-405B所有层的Q/K/V/O、gate/up/down及lm_head，分别449/561/883张不同矩阵。各矩阵地址互不重叠，同一权重跨token地址不变；每个矩阵访问全部元素对应的PIM tile，不是取前128输出，也没有把所有层别名到同一小矩阵。
2. 功能TLB用64项4路L1、1536项6路STLB、VPN模组数、LRU、同步串行填入；最小4KiB粒度指令内去重。行/列主序×4KiB/2MiB×三模型，完整连续两token，共12项。层间/矩阵间/token间都不清TLB。活跃GEMV权重地址分别59.575/133.102/752.039GiB，宿主不分配对应权重值或逐页映射表。
3. 同时启动真实SmolLM2-1.7B混合trace的新full_pages baseline/L1/STLB三项。它包含完整24层、169次GEMV/token和普通CPU流量，1个decode预热、1个decode测量。沿用Stage537二进制，但复用Stage536的只读完整trace/物理布局和MMU；只用本轮新baseline比较。
4. 新增独立Python标签/页面参考、原始计数导出校验、模型几何校验和时序结果验收脚本。旧matrix_base_vector结果被新验收器明确拒绝，不能误当Stage539基线。

代码入口：[README](../../experiments/stage539-full-model/README.md)。方案：[PLAN](../../reports/stage539-full-model/PLAN.md)；结果：[REPORT](../../reports/stage539-full-model/REPORT.md)。

## 验收与当前结果

- 4项独立Python/C++逐矩阵逐token比对通过，包含跨矩阵替换、跨token状态保留、超STLB容量和指令内同页复用；2项行/列元素覆盖检查通过。
- 12/12功能序列case通过；24份完整token汇总由原始整数重新计算，全部矩阵形状、层数、独立地址、指令总数和文件哈希核验一致。不是抽样结果。
- 首次145个小证据文件已下载并逐文件核验，包SHA256：`9b3854003bd56840ef38686da4608f50616b7be9dfe05ca51c7ace641761a04e`。复算工具：[verify_functional.py](../../experiments/stage539-full-model/verify_functional.py)；机器可读结果：[functional-verified.json](../../reports/stage539-full-model/functional-verified.json)。
- 4KiB列主序第二token的STLB tag miss分别15,780,419、35,583,940、197,564,888次，与第一token相同。权重跨token复用不代表之前的映射仍驻留TLB。
- 在当前固定布局/容量/串行顺序下，4KiB行主序STLB miss约为列主序的15–16倍；2MiB降低miss，但405B行主序仍有2,391,553次。仅为功能标签计数，不是独立walk或性能损失。
- 21:55:48北京时间现场：真实baseline已进入测量阶段，进度记录喂入60,000,013条；L1 Oracle喂入70,000,014条，也在测量。两者完整进程命令、启动时刻、PGID/SID与启动记录一致，CPU时间持续推进。STLB Oracle排队由控制器自动入场。当前0/3时序case最终验收，不提前报告新加速比。

## 来源、版本与比较边界

- 模型结构来自此前固定官方配置，revision/blob SHA保存在各模型合同和`pinned-inputs.json`。GQA的K/V形状按KV头数展开；使用BF16两字节权重和32×32 PIM块。
- 功能源码/二进制SHA保存在[evidence/functional-plan.json](../../reports/stage539-full-model/evidence/functional-plan.json)，全部源文件和原始计数有独立SHA清单。
- 时序冻结二进制：`97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739`；物理布局内容身份：`29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`；MMU：`2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`。
- 真实trace总指令104,077,657，测量退休50,839,817，测量PIM1,671,168；输入身份按原采集SHA与size/mtime/device/inode复核，未重新hash大文件。
- 功能序列没有CPU/attention/KV流量、walker并发/合并、PTE缓存/DRAM时序或数值计算；活跃权重地址容量不是RSS，不是每个瞬间的TLB working set。每矩阵2MiB对齐、留间隔与五个向量缓冲区复用是声明的参考布局。
- 功能表按千条PIM归一，真实时序表按全部退休指令归一，Xeon又是x86退休指令，禁止直接横比。2MiB功能模型不是服务器THP实测。
- 新full_pages基线与旧matrix_base_vector地址契约不同；不得混用Stage536旧baseline，也不以单矩阵旧baseline算全模型收益。当前真实窗口为1+1，不是8+8或稳态。

## 资源、失败与自动接续

新目录`stage539-full-model-v1`，并行总RSS<8GiB、进程地址空间12GiB、系统MemAvailable≥32GiB、磁盘≥115GiB、新文件<512MiB、零进程swap。时序CPU2/6最多两项，功能CPU8/10最多两项且已结束。完整trace沿用12小时/项上限，全模型功能序列3小时/项，没有扩大物理资源。21:55快照RSS合计1,834,266,624B，MemAvailable37,589,180,416B，磁盘127,344,558,080B，本轮新增8,094,401B；资源快照不是后续运行保证。

正式case无失败。开发时系统`python`别名不可用，改用现有bundled Python；自动监测首次创建因缺少destination被API拒绝，补齐`destination=thread`后唯一任务`stage539`创建成功。功能控制器初始cmdline读取为空属于启动竞态，后续以实际case身份、CPU时间和完整输出验收，不据空命令或旧PID判断运行。

沿用用户夜间监测与自动接续要求，新增本聊天每30分钟heartbeat；保持无状态变化时安静，只处理本轮三项时序case。控制器自动排队，不再请求普通调度确认。详见[MONITOR](../../reports/stage539-full-model/MONITOR.md)和[CHECKPOINT](../../reports/stage539-full-model/CHECKPOINT.json)。全部验收、结果导出及Git同步后暂停监测；若失败先留证，不盲目重跑。

本次只提交Stage539工具、已核验的小证据、报告、检查点和日志索引；不提交归档/本地原始展开目录、大trace或其他未提交源码。首次目录参数暂存被自动审核拒绝，担心包含未授权大文件；已逐一列出并检查49个文件（最大约316KB），改为明确文件清单后通过，未放宽审核。两个任务专属.gitattributes保留源码/证据原始字节，避免Windows换行转换破坏源身份或SHA复核；未修改根目录既有属性文件。普通commit/push与远端核验结果单独补记。

提交校验发现Git仍复用了属性生效前七个JSON/CSV/报告文件的LF转换缓存，首次逐字节检查未通过。首次本地提交已产生，未改写它；对这七个明确文件按新属性重新暂存，再次检查全部49个任务文件的本地/索引字节一致后追加纠正提交。所有数值、原始事件和实验定义未变，正式实验未重跑。

## 22:06新完成L1 Oracle及同步状态

完整模型L1 Oracle在22:06:10结束，宿主运行2585.68秒；测量周期157,901,727，退休指令50,839,817，PIM指令1,671,168，PIM翻译请求55,391,232，IPC0.321971。服务器和本地validate_replays.py均通过full_pages、同布局、全部指令/翻译/data/计算/128B返回守恒验收。PIM有效miss和独立walk为0，自然tag miss仍单列，不能把Oracle中的自然标签状态当作baseline统计。baseline未完成，暂不计算speedup。

STLB Oracle已由同一控制器自动启动；22:11快照仍有baseline/STLB两个真实进程，现场资源正常。本地新增157文件独立快照，包SHA256`62d07bd6c2b179753cd4770a4985a02750b45fb148ad9b6c60ecb5336567e081`；保留前次145文件快照。两包存在共享文件。

普通推送两次均因连接GitHub 443超过约21秒失败。实验初始提交`7bd778a`及字节保存补记`08c8099`已在本地；远端最后成功核验仍为`e031974`。本地已保存、GitHub未同步，后续监测按既定规则普通重试，不force、不覆盖远端。

## 22:19完整模型baseline/L1配对通过

baseline随后完成并通过同样验收；22:19:43导出160文件快照，SHA256`19fa792c0f38ee49930665a5037a3e1cdd8d95b634c12de55906cd7bab9c16cf`，本地逐文件校验和独立结果验收通过。baseline测量周期170,047,991、IPC0.298973；L1 Oracle周期157,901,727、IPC0.321971。两者CPU翻译请求13,429,301、PIM翻译请求55,391,232、退休指令50,839,817完全相同；同版/同布局配对得到周期下降7.14284475%、speedup与IPC比1.076922933。

baseline PIM自然L1 miss MPKI708.219819、自然STLB miss MPKI16.437530，分母为全部ROI退休指令；独立PIM walk835,681次、平均63.250509周期。合并等待共4,811,549次，其中walk路径合并1,995,952次；后者不能再当独立walk相加计算总翻译损失。当前只验收2/3时序案例，STLB仍执行，自动监测继续。这个1.7B、1+1结论不能移植成32B/72B/405B时序收益或稳态结论。

## GitHub同步完成补记

第三次普通push成功，`git ls-remote`核验分支`codex/pim-vecmat-20261028`为`6c780b2b6fd669027d7e06e7a115b4796ecd8f69`，包含本轮代码、12项功能结果、baseline/L1配对、证据和日志。前两次网络失败记录保留。此同步回执单独提交，不改实验定义或原始结果；STLB仍由既有控制器继续执行。
