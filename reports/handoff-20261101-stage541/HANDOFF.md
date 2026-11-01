# PIM地址翻译研究：新对话交接

数据冻结：2026-11-01 14:16:45（北京时间）；服务器现场核验：14:13:56。
这是持续实验的交接快照，不是实验结束声明。以后先读仓库最新CHANGELOG与实时检查点，不能把本页的数量和PID永久当作当前状态。

## 1. 新窗口先掌握的五件事

1. 用户研究的是PIM新ISA下LLM/科学计算的地址翻译瓶颈与预取。当前主线为带PIM扩展的ChampSim；真实Xeon perf实验是另一个仓库和另一类证据。
2. Stage541正在自动运行。冻结时84/120正式项＋2/2 gate已验收：1.7B60/60，7B24/60，剩36项。当前是第5层、前4层预热的baseline。不得重启原队列或重跑已完成case。
3. Stage542科学采样176/176正式＋4/4 gate已完成。两种GESUMMV校准通过；ATAX/BiCG共6项优化收益误差检查失败，原结果保留。
4. 用户刚追问“为什么不多核并行”“超大模型为什么没跑”。LLM仍是单模拟器串行；两项并行只做了可行性解释，未实现。32B/72B/405B只有全模型权重地址序列的功能TLB结果及选层规则，没有真实CPU/PIM混合采样trace或有时序Oracle/PTW结果。
5. 本次只生成交接与归档，不关闭聊天、不停止实验、不删除监测。现有heartbeat stage541-7b仍属于旧聊天；新窗口不要另建重复队列、collector或监测。

## 2. 路径、仓库与版本

| 项目 | 位置／用途 |
|---|---|
| 当前本地仓库 | C:/pim_gemv |
| 当前分支 | codex/pim-vecmat-20261028 |
| 保留的另一数学表示分支 | codex/pim-matvec-20261028；不是当前运行分支 |
| 项目GitHub | https://github.com/fallsnow383hust-spec/pim-gemv-stack |
| 交接前已同步代码头 | a3534a444e5c1c2417ca735fde5c0ca5480e8095；本次交接提交见PUBLICATION.json |
| 服务器SSH | pim-server |
| 身份文件 | C:/Users/feiya/.ssh/id_ed25519_codex_pim_server；只能给SSH使用，不读取内容 |
| 服务器仓库根 | /home/xfy/projects/pim-gemv-stack-stage512-20260927 |
| 当前任务RAM目录 | /dev/shm/pim-stage541-20261029-v1 |
| 本地报告 | reports/stage541-layer-sampling、reports/stage542-science-sampling |
| 真机实验本地仓库 | C:/pim_gemv/standalone/xeon-llm-perf |
| 真机GitHub | https://github.com/fallsnow383hust-spec/xeon-llm-perf |
| 真机服务器项目 | /home/xfy/projects/xeon-llm-perf |
| 另一Virtuoso项目 | /home/xfy/projects/Virtuoso-cpu-prefetch；不要改动或终止其CPU14/15任务及SMT伙伴 |

根README、EXPERIMENT_STAGES及native工作树包含早期说明和其他未提交改动，不能据它们重新构建来替换当前冻结二进制。交接前已有未提交路径见PREEXISTING_TRACKED_CHANGES.txt；本轮仅提交明确的交接、结果和日志文件。

## 3. 当前PIM模型到底做什么

- 数学约定为向量乘矩阵：y_new = y_old + xA。输入BF16，部分和FP32；当前真实trace时序主线为列主序布局，32×32块。数学上写Wx或xA不等于改变了实际地址，必须看维度、stride与地址公式。
- 按每条指令完整矩阵/向量字节访问范围涉及的页面建模，指令内同页去重，允许TLB复用和正在进行的walk合并。当前full_pages不能与旧matrix_base_vector的baseline混算收益。
- 地址与源操作数就绪后可以提前做翻译；旧累加器未就绪不必阻止翻译。PIM部分和返回后，CPU合并仍等待旧累加器。大量同页合并本身不是重复独立walk，也不能仅凭总次数判成软件bug。
- 计算保持有限资源黑盒：2组、每块96周期（2GHz下48ns，建模假设）、每组一次计算、有限队列/结果槽；每条返回128B，CPU合并4周期。不是每个PU的电路级仿真。
- PTE与CPU数据使用已有共享cache/DRAM层级。PIM矩阵/向量取数、bank行状态及PIM数据与PTE的共享争用仍抽象，PIM返回也是独立抽象lane；不能把它描述成完整PIM内存控制器。
- L1/STLB Oracle只干预PIM翻译，CPU普通翻译机制保持。Oracle改变时序和共享状态后，自然tag统计不是baseline的影子计数；有效miss必须另列。

冻结模拟器SHA256：
`a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe`

冻结stream_native.py SHA256：
`963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493`

政策canonical SHA256：
`7bcae73af04709c7e56067c73a80b172c3a24691c8ec6383c74b9a31d0aa6276`

这些身份及其余配置哈希见resume-plan-20261101.json、POLICY.json和各result.json。不要为了写日志重新扫描/hash模型GGUF或历史大trace。

## 4. Stage541的实验定义与已知结果

两个实际模型均全层BF16/F32 KV、context256、单应用线程，输入是已有1个decode token预热＋1个token测量的捕获。不是8＋8，不包括prefill测量，不称长期稳态。

每模型：完整参考4项；7个样本单元×前1/4层连续预热×baseline/PIM L1/PIM STLB/pc_role_stride，共60项。另有两个入口等价gate。

七单元＝入口＋首层＋三个中间代表层＋末层＋输出头/结束段。每个选中层保留连续CPU、attention、KV及所有权重投影，不是单矩阵重复。

| 模型 | 总层数 | 选中层（从1开始） | 状态 |
|---|---:|---|---|
| 1.7B | 24 | 1、5、12、19、24 | 60项全部完成，校准通过 |
| 7B | 28 | 1、5、14、23、28 | 24/60；尚无完整加权采样误差 |
| 32B | 64 | 1、11、32、53、64 | 仅定义规则，真实混合采样未运行 |
| 72B | 80 | 1、14、40、66、80 | 同上 |
| 405B | 126 | 1、22、63、104、126 | 同上 |

“前4层预热”指测量某层之前，先详细回放紧邻的4层历史但不计入该样本测量；不是多生成4个token。首层的前置历史可跨上一token末尾，不能用同一矩阵反复访问替代全模型历史。

完整decode参考（每行均使用自己的完整baseline）：

| 模型 | baseline周期 | L1 Oracle周期减少 | STLB Oracle周期减少 | 步长预取周期减少 |
|---|---:|---:|---:|---:|
| 1.7B | 170,047,991 | 7.142845% | 6.507115% | 1.491106% |
| 7B | 448,658,956 | 9.506743% | 9.264790% | 0.056976% |

7B完整预取变化小于预声明的0.1个百分点分辨线，不作为明确提速证据。1.7B采样最大周期误差0.342416%、最大收益误差0.227287个百分点；不能据此外推7B或超大模型。

本次新增独立复核：7B第5层前1层预热四项，周期依次14,651,900／13,240,366／13,275,660／14,615,409；相对自身baseline周期减少9.633795%／9.392911%／0.249053%。40个来源小文件SHA、255份资源及8个旧子进程验收通过。

此前首层前1/4层预热共8项已齐；L1收益8.521961%／9.177828%，STLB8.345356%／8.922618%，预取−0.051523%／−0.042009%。局部结果受前置历史影响，但还不能判断整个7B的采样误差。

计算口径：周期减少=1−C_case/C_baseline；speedup=C_baseline/C_case；IPC=I/C。自然tag与有效MPKI均明确分母为全部测量退休CPU＋PIM指令；一条PIM覆盖多页，MPKI可以大于1000。独立walk均值=walk周期和/独立完成walk数，walk为0时均值null。合并等待不重复算独立walk。

七单元齐全才按冻结权重加权原始周期和计数，再求MPKI、平均walk延迟、IPC及收益；不平均各窗口speedup或walk均值，不按结果删样本或调预热。工程校准阈值及负值处理按POLICY.json；不是ISCA官方标准。

## 5. 科学、超大模型和真机证据要分开

Stage542使用既有真实ATAX/BiCG 2048×3072、GESUMMV2048²/4096²捕获，完整8次预热＋32次测量迭代；选第1/6/16/26/32轮做完整迭代采样。4核独立模拟器并行，176正式＋4gate均已完成。两种GESUMMV校准通过；ATAX/BiCG共6项收益误差超标。它不是新采万阶矩阵。

| 科学完整参考 | L1周期减少 | STLB周期减少 | 预取周期减少 |
|---|---:|---:|---:|
| ATAX2048×3072 | 0.981589% | 0.251448% | −0.112242% |
| BiCG2048×3072 | 0.552683% | −0.288023% | −0.029337% |
| GESUMMV2048² | 2.086464% | 1.713040% | 0.279351% |
| GESUMMV4096² | 1.737135% | 1.440636% | 0.162527% |

Stage539的32B/72B/405B：完成3模型×2布局×4KiB/2MiB的12项功能TLB序列，覆盖所有权重投影和连续两个token，有独立地址和跨层历史；没有真实数值推理、普通CPU/attention/KV流量、walker并发/PTE时序，因此不能给真实完整decode IPC、PTW延迟或Oracle性能。其MPKI分母为PIM指令，与Stage541不同。

Xeon perf：另一个仓库。原llama.cpp补丁CPU路径，prefill AMX、decode AVX-512 BF16，无oneDNN；真实4KiB/THP对照不是TLB Oracle。六模型GEMV-only和14B完整decode配对已补齐，224正式＋80对应gate。14B decode A/B页策略耗时减少5.027760%/1.564220%，14B GEMV为−2.413464%，负结果保留。详见paired-completion总报告，不跨插桩版本相减算GEMV占比。

perf中L1路径代理=(STLB_HIT+WALK_COMPLETED)/I×1000，不是精确全部L1 miss；WCPI=WALK_ACTIVE/I不是CPU翻译停顿CPI。不能将大页时间差全部归因page walk，不能把真机事件直接换算PIM Oracle收益。

Virtuoso：已有CPU翻译/预取实验，不应仅凭pim_trace_*钩子名称认为已完成PIM ISA接入；Stage540已核查这一点。当前另一项目正在运行，勿影响。

## 6. 活动任务与恢复纪律

当前入口：RAM目录下resume_controller.py；用户服务pim-stage541-resume-20261101.service。它于2026-11-01 11:40:04启动，仅执行旧队列未运行的48项后缀。

现场核验身份：controller PID2799048，start_ticks171520779，PGID/SID2799048。这些只用于定位；以后必须重新核验/proc完整命令、start_ticks、PGID/SID和affinity。当前指针controller-current.json指向resume-controller.launch.json，不是旧controller.py.launch.json。

本地隐藏收集助手：collector_loop.py，身份文件collector-launch-resume-20261101.json；本次核验PID13376，StartTime=2026-11-01T03:41:00.9984433Z。它每60秒回传小证据、独立验收、新样本SHA归档后才确认释放本轮RAM副本。它从不启动模拟器。

**不要并发运行collect_once.py。**助手活着就读其检查点。若助手确实消失，先排除残留collector/collect_once，再按MONITOR以新日志名、WindowStyle Hidden恢复仅收集助手。不能因此重启模拟器。

安全只读入口（从C:/pim_gemv执行）：

```powershell
& 'C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' -X utf8 -B experiments/stage541-layer-sampling/live_resume_status.py
```

核对state/current、resources、事件尾部和当前日志是否前进；prepare只表示生成样本，不是模拟器计算开始。活动任务转阶段是正常现象。

旧中断：10月30日入口样本等待本地归档期间，发生task process swap保护；本地曾有51次SSH超时、旧助手退出原因/时刻未记录。已完成测量证据通过。原失败在recovery-20261101和milestones/resume-prior-state-20261101.json，禁止覆盖或据此重跑已验收结果。当前服务禁止本任务swap，并保留故障快照。

## 7. 当前硬边界

| 项目 | 本轮限制 |
|---|---|
| 模拟器／输入 | CPU6单模拟器、CPU2输入；目前仍串行 |
| 任务RSS＋RAM目录 | 小于8GiB |
| 系统MemAvailable | 至少32GiB |
| 单进程AS | 12GiB |
| swap | 进程为0；服务memory.swap.max/current均为0 |
| RAM目录／单新缓存 | 小于512MiB／384MiB |
| 本地新采样trace | 小于8GiB |
| 服务器新持久文件 | 0；不要因归档在服务器落盘大文件 |
| 每回放／准备 | 12小时／6小时 |
| 累计控制器预算 | 72小时；旧运行89896秒，接续最多169304秒 |

无进程的停止间隔排除，但运行中的归档等待计入，不能重新重置72小时。旧14B真机40GiB等额度不能挪给当前任务。

本次现场RSS＋RAM约2.56GiB，系统可用约43.65GiB、swap0。资源有动态波动，后续必须现场准入，不能把快照当预留。旧任务多轮磁盘保护阈值不同；当前通过RAM流式运行避免新增持久服务器文件，不擅自降低旧线。

## 8. 代码与工具索引

| 位置 | 作用 |
|---|---|
| experiments/stage541-layer-sampling/policy.py、prepare.py | 冻结选层、分段权重与完整ROI；prepare不能在现有目录重跑 |
| stream_native.py、input_contract.py | 保留真实PC/VA/CPU访问宽度/依赖，流式取完整层；语义输入配对 |
| run_remote.py、validate_case.py | 有界单case、原始计数/后端守恒和退出验收 |
| resume_contract.py、resume_controller.py | 只接续未运行后缀，保持旧结果及累计预算 |
| collector_loop.py、collect_once.py | Windows单实例收集；OS锁、SSH保活、900秒传输上限 |
| summarize.py | 七单元齐全才加权；入口会写validation，勿与常驻助手竞争 |
| audit_resumed_cases.py | 只读独立复核命名完成case，按自身baseline配对 |
| live_resume_status.py | 只读现场进程、cgroup、资源与日志 |
| experiments/stage542-science-sampling | 已结束的科学采样与四核调度，勿重新deploy/run |
| experiments/stage539-full-model | 超大模型功能地址序列，不是完整时序LLM执行 |
| standalone/xeon-llm-perf | 真机perf、同版页对照与算子ROI；独立Git仓库 |

整流SHA包含producer_result输出路径，逐case可不同。配对用冻结转换器＋源stat＋完整语义header/VM/ROI/计数，原SHA仍保留；不能冒称已取得独立指令体hash。

## 9. 待办与用户最新意图

优先完成当前7B剩余36项和最终采样误差报告。途中不要因一个正常等待就停下，不要重复询问已授权的普通接续。

用户要求充分使用物理核：服务器核查为28物理核/56逻辑CPU。单个模拟器单线程不等于多个case必须串行；同预算下两项并行有可行空间，但尚未切换。真正实现需处理唯一调度所有者、case认领/去重、状态文件并发、总进程树资源预算、收集兼容与同输入计数等价，不能启动第二个原控制器碰运气。

用户原目标包含几十B/几百B模型和万阶科学矩阵。超大模型目前缺少可信混合trace生成：现有采样器只截取已有完整捕获，选5层不等于自动获得5层真实记录。需要保留全模型独立矩阵VA、CPU/attention/KV、前置历史，明确实际执行捕获与结构合成的区别。不能回到单矩阵重复，也不能把功能TLB计数包装成Oracle/PTW时序。相关输入设计与预算准备可和小模型校准并行推进；当前监测范围本身没有启动新大模型。

行主序／列主序两种布局均需研究，但当前真实trace时序结论只覆盖冻结列主序；另一布局要独立匹配基线，不能只换公式后沿用旧计数。

后续结论要说明当前短输入、单线程、1+1、固定PIM假设等边界。用户希望按计算机本科生水平解释，先回答具体问题，少用术语、不要长篇空泛计划或重复确认。

## 10. 新旧窗口与归档使用

先把NEW_CHAT_PROMPT.txt粘贴到新窗口，或上传本目录ZIP，再让新助手读HANDOFF.md、STATUS.json和仓库最新CHANGELOG。归档内package/repository是精选小文件快照；没有模型、历史大trace、密钥、编译产物或完整环境，不能单靠ZIP重放全部实验。

现有stage541-7b仍ACTIVE并指向旧聊天；本轮未更改其目标、未创建新聊天、未关闭旧聊天。新窗口若接管自动监测，应先检查现有自动化，迁移现有条目而非新建重复条目；确认交接后再避免两窗口同时修改同一报告/Git索引。服务器控制器与本地collector保持唯一。

完整文件清单与校验见MANIFEST.json、SHA256SUMS.txt；ZIP外部SHA见ARCHIVE.sha256。VERIFY.json记录内容SHA和ZIP CRC检查。文件路径导航见SOURCE_INDEX.md。PUBLICATION.json是晚于归档生成的外部发布回执，不在ZIP清单中，记录本次日志Git同步结果；如未来网络失败必须写明本地已保存、GitHub未同步。
