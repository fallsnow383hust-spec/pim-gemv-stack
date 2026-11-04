# 已授权五项接续：以最新现场为准

首先读最新人类消息、CHANGELOG 顶部、docs/change-log/2026-11-04-qwen32b-replay-continuation-start.md、本目录 AUTHORIZATION.json、CHECKPOINT.json、REPORT.md、continuation.json、deployment-independent-check.json、waiter-launch.json、waiter-identity.json、sender-launch.json（若存在）、publication.json 和实时 active/progress/completed/result/failure。历史 PID 只定位，不是存活证明。

原 17:32 截止已真实触发并保存两端退出：旧 reports/qwen32b-replay-20261104/deadline-server-1732.json、deadline-windows-1732.json、deadline-evidence。9/14 已独立验收，禁止重跑旧 validated 项或已有 independent-audit。原 layer-011-warm4 partial 失败保留。首次准备因跨主机时钟约 0.31 秒偏移拒绝，在未部署前修正新鲜度检查并通过 25 项离线测试，原失败保留；不改绝对截止。

最新授权“允许剩余项目接续到21:00”，最终截止 2026-11-04T13:00:00Z，等待/传输/验收计入。仅剩 5 项 layer-011/032/053/064-warm4 与 head_tail-warm4，完整 job 对象与原 14 项冻结清单一致。不扩窗口、模型或硬件，不采集/参考/门禁/Oracle/优化矩阵。

独立接续根已部署并核对 11 份小文件 SHA，不得再次运行 prepare_continuation.py。服务器根 /home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-cont1；唯一系统服务 pim-qwen32b-replay-cont1-20261104.service，普通用户 xfy、system.slice，端口17737。SSH pim-server，身份路径 C:/Users/feiya/.ssh/id_ed25519_codex_pim_server，不读密钥。禁止读取/打印/提交 replay-session.key。

17:39 唯一 Hidden waiter 已启动，完整身份见 waiter-launch.json、waiter-identity.json；17:41 现场 CPU2 验证见 windows-live-1741.json。不得重启它。非交互 sudo 返回需要本人认证，17:46 直接 CMD 入口已打开且 SSH 子进程核对，见 auth-window-reopen1.json。服务尚未启动时只等本人认证；不要重复要求实验授权或打开多个认证连接。waiter 检查合法服务后自动启动唯一 sender。若新 controller.once/sender.once/failure 已存在，先读现场，不盲目重跑。

服务出现后独立核对 systemctl 的 InvocationID/MainPID/ControlGroup 与实际 /proc 完整命令、start_ticks、PGID/SID、CPU、limits、cgroup；与 listener.json、runs/<case>/launch.json 对照。Windows 按 CIM 完整命令和 CreationDate ticks、Get-Process StartTime ticks 分别核对，不混用两种时间。输入/控制器/Windows helper CPU2，模拟器 CPU6。新 InvocationID 必须保存到 checkpoint，不能借用旧服务 invocation。

memory.high/max=max，RSS 只观察；不恢复 8GiB RAM 停机。swap.max/current=0、VmSwap=0、AS128GiB、整机 MemAvailable>=32GiB、磁盘>=32GiB，队列<16MiB。原保留 trace 和 walker 累计<8GiB，块<=128MiB，无服务器完整 trace。禁止扫描/hash 旧 trace/GGUF。walker 每行16个 little-endian uint64/128B，单项<128MiB；收回前按原输入验收回执元数据、旧两端 walker 实际尺寸（包括原 partial 15,867,904B）、新两端 walker 与待收回副本及256MiB余量核总预算，不能漏掉旧 partial 或服务端副本。

新 case 仅在 result.status=validated、producer.status=complete、simulator_returncode=0 后收回小 job/config/output/observer/metrics/launch/result/sha256 和资源证据，两端 SHA 一致才收新 walker 并作独立审计。每项已有审核进程或 independent-audit.json 时先读回执，不能重复。审核命令使用 C:/pim_gemv/experiments/qwen32b-replay/audit_completed.py <本目录/accepted/case> <本目录/settings.json> <本目录/jobs.json>；需要的 launch-evidence/build.json 与 layout-acceptance.json 已复制小回执。随后用 experiments/qwen32b-replay-metrics/collect_metrics.py 按已有 CLI 完整导出，不覆盖旧结果。合并总完成数时把旧9项与新 validated 项求并集。

输入完整、性能和旧严格数值失败分报；本轮是64GiB新基线，不能拿旧32GiB布局算speedup。observer-coverage 的独立 output-group、驱逐唯一页/按角色再访、全部资源占用者因果边缺口仍保留，不重复重放补不存在的证据。32B 全CPU清单没有独立全流比较；请求/entry延迟和不等于净全局周期。

非截止失败先保存触发样本及真实身份，只处置本任务已核验进程，不自动重试。21:00 后不再计算，只保存结果/失败/partial 和退出。按 AGENTS 更新本报告、checkpoint 和 dated log；分支 codex/pim-vecmat-20261028，只暂存本任务小文件，排除秘密、大输入、CHANGELOG其他8行。查远端祖先后普通 push，独立 ls-remote 精确 HEAD 才算同步，失败如实写本地已保存/GitHub未同步。原9项内容612217af已同步；当前新内容看publication。全部完成或明确终止且两端无残留、报告和同步状态保存后，删除监测32b-replay-11-4，不关闭/归档聊天。正常无有意义变化安静，仅阶段完成、新故障、同步完成或必需用户操作通知。


17:57现场更正：17:50的认证连接现已结束。sudo日志确认同一认证进程3380736在17:51:39报告“conversation failed”和“auth could not identify password”，不能解释为用户输错密码。新服务仍not-found，controller.once/listener/运行失败均不存在，服务未曾启动；Windows无发送器或认证SSH残留，唯一waiter仍为原命令及双时间戳、CPU2。见authentication-ended-1756.json、windows-live-1755.json、identity-verification-1757.json。下一步由用户在自己的终端运行本目录start-continuation.cmd并完成sudo，原等待助手保持唯一，不重新部署或询问实验授权。原21:00截止不变，不能承诺等待后仍能做完5项。

17:55普通push后独立ls-remote精确匹配8f5cb9fcd5e64d37753932900fc9c79502f98fd4，原截止证据、接续修正及部署记录已同步。此次认证结束的新现场另按publication回执同步，不能把旧17:50等待连接当成当前状态。


18:13同步接续：独立ls-remote恢复，远端精确为8f5cb9fcd5e64d37753932900fc9c79502f98fd4，确认是本地1a0dd3d3的祖先，准备普通补推认证结束及超时证据。18:03与18:13两次现场均核验同一完整命令、CIM/StartTime ticks及CPU2等待助手；新服务仍未启动，无新once/失败或发送残留。未重开认证窗口、服务或任何实验。实际推送和精确HEAD结果另存publication回执，原失败记录不覆盖。


## 18:29接续启动，18:36独立核验通过

用户认证后的新system.slice服务已运行，InvocationID为17f95743b37749929bada41e121e999e。原唯一waiter自动启动sender，18:29:48开始layer-011-warm4；没有重开认证窗口、重复部署/启动或再询问实验授权。原9项保留，剩余清单固定5项。当前控制器3457568/start_ticks199898894/CPU2，模拟器3457651/start_ticks199899189/CPU6；Windows waiter28420、sender26312和SSH15668均按完整命令、CIM CreationDate和StartTime分别ticks核验。此为时点身份，后续PID只定位。

实际/proc完整命令、PGID/SID、system.slice、xfy、CPU及AS128GiB独立核对通过，memory.high/max=max、swap.max/current及两进程VmSwap=0，主机可用50,810,884,096字节、磁盘55,339,978,752字节。任务RSS仅观察，没有8GiB停机。初始launch.json读到exec瞬间空cmdline，保留原文件；同PID/start_ticks现有完整命令，实际memfd可执行文件SHA与冻结081e0425完整值相同，11份新部署小文件SHA也通过。证据见identity-verification-1836.json、startup-sha-independent.json、startup-evidence/collection.json及windows-live-identity.json。

18:36已发送700万/40471856条，仅是输入传输进度，不代表退休或验收。尚无本case完整结果，不提前审核；总完成仍9/14。绝对截止仍2026-11-04T13:00:00Z，运行中的controller/send和systemd均使用本次21:00范围，不能重置。后续以实时active/result/identity为准，原17:50/18:13等等待状态仅是历史。详情见[接续运行日志](../../docs/change-log/2026-11-04-qwen32b-replay-continuation-running.md)。


## 19:01第十项完成，19:10独立验收通过

layer-011-warm4于19:01:31正常完成，宿主耗时1903.59秒。模拟器与发送SSH均退出0，producer complete，两端归一化内容摘要一致。新小证据与31,200,768字节walker的两端SHA核对后，只执行了一次离线审核：8,094,371条测量指令、476,160条PIM、29,571,066周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,756条walker的唯一ID和时间戳交叉核对通过。27组统计中的14,815个原始字段及56项派生比率全部导出。输出SHA为bb9d62000d69cb93ed131fbe484ad40ddf5b3af746a5c48abb24ccaaddeb4baa。

1902份资源样本均通过：最大任务RSS16,838,893,568字节只观察，最小整机可用44,666,548,224字节、磁盘55,306,887,168字节，swap为0；最大采样间隔1.0052秒，不声称覆盖间隙。收回前保守预算7,392,440,769字节，小于8GiB，包含原保留输入、旧两端walker、原partial15,867,904字节、新服务walker、待收副本与256MiB余量；未扫描旧trace/GGUF。证据见accepted/layer-011-warm4、walker-budget-layer011-1907.json及acceptance-layer011.json。

第11层同测量窗口、指令/PIM数量、binary、config、MMU及64GiB布局的1/4层预热对照为29,559,280与29,571,066周期，增加11,786周期（+0.0398724%）。保留这一增加，只称预热敏感性，不是PIM优化收益。输入完整、性能与旧数值失败仍分报；observer部分覆盖及32B全CPU无独立全流比较的边界不变。

原控制器自动进入layer-032-warm4，当前总计10/14。旧第11层模拟器和SSH已退出；第32层模拟器3458726/start_ticks200089580、CPU6及SSH52820的完整命令、双时间戳、资源均独立核对，新memfd可执行文件SHA仍与冻结值一致。原launch捕获的exec瞬间空cmdline保留，以完整实际身份补证，不重启或重新审核。第32/53/64层及head_tail的4层预热仍由同一控制器顺序执行，禁止重跑已验收项。

按此完成项的31.73分钟及剩余输入条数线性外推，全部结束约21:10；该估计没有把emitted当作退休进度，后续吞吐和验收仍有不确定性。最终授权仍21:00，不延长、不保证剩余4项全完成，到期保存结果及partial。新日志及本项证据的GitHub状态以publication.json精确HEAD回执为准。


## 第32层4层预热完成，累计11/14

第32层于北京时间19:33:31正常结束，宿主耗时1919.57秒，模拟器及发送SSH退出0，producer complete；服务端与Windows归一化内容摘要一致。新小证据与31,197,056字节walker的两端SHA通过后，仅执行一次原audit_completed.py：8,094,371条测量指令、476,160条PIM、29,573,231周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,727条walker唯一ID和时间戳交叉通过。27组统计的14,815个原始字段及56项派生比率全部导出。输出SHA为faa77f115819809eb8d9f52c21e1fd2a542cc702b1c3a99418f3100512061674，walker SHA为25bb23716ca47cbf767dfeaadf317d84dca10a5916b03b5cb3c1b060a9480366。

1918份资源样本全部符合守卫：最大任务RSS16,180,817,920字节只观察；最小整机可用45,344,370,688字节、磁盘55,273,889,792字节、swap为0，最大采样间隔1.0053秒，不声称覆盖间隙。收回前预算7,454,834,881字节，包含原保留输入、旧两端walker、原partial15,867,904字节、接续各项及待收副本和256MiB余量，小于8GiB；未扫描旧trace/GGUF。

同测量窗口、指令/PIM数量、binary、config、MMU和64GiB布局的预热对照：warm1为29,556,527周期，warm4为29,573,231周期，增加16,704周期（+0.0565154%）。保留该增加，仅称预热敏感性，不是优化收益或整模型结论。原11项均不得重跑或重复已有审核。

控制器自动进入layer-053-warm4，第32层旧模拟器3458726和SSH52820已退出；新模拟器3459697/start_ticks200281582/CPU6、新SSH52764/CPU2的实际完整命令、cgroup/AS及CIM CreationDate和StartTime分别ticks核对通过，新memfd可执行文件SHA仍与冻结值一致。控制器3457568/start_ticks199898894、InvocationID17f95743b37749929bada41e121e999e保持不变。证据见identity-verification-1939.json、live-check-1939.json、windows-live-1939.json、acceptance-layer032.json与accepted/layer-032-warm4。

剩余第53/64层及head_tail的4层预热由现有控制器顺序执行；按本项约31.99分钟线性外推全部结束约北京时间21:11，不是保证。最终21:00截止仍不延长，届时只保存已完成及partial/退出。旧严格数值失败、observer部分覆盖、32B全CPU无独立全流比较边界不变；请求/entry周期和不当作净全局周期损失。新结果的GitHub同步状态以publication.json精确HEAD回执为准。


## 第53层4层预热完成，累计12/14

第53层于北京时间20:05:34正常结束，宿主耗时1922.57秒，模拟器及发送SSH退出0，producer complete；服务端与Windows归一化内容摘要一致。新小证据与31,202,944字节walker的两端SHA通过后，仅执行一次原audit_completed.py：8,094,371条测量指令、476,160条PIM、29,582,523周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,773条walker唯一ID和时间戳交叉通过。27组统计的14,815个原始字段及56项派生比率全部导出。输出SHA为2bb3685efa4be0415384362fefba1e4046b0fc52794bb6613304f55a045e3eeb，walker SHA为b3a7505178f25a8e442f8bf49c4429736b3a8a9e4003aef802f408cf54458285。

1921份资源样本全部符合守卫：最大任务RSS16,395,436,032字节只观察；最小整机可用44,912,128,000字节、磁盘55,240,839,168字节、swap为0，最大采样间隔1.0053秒，不声称覆盖间隙。收回前预算7,517,240,769字节，包含原保留输入、旧两端walker、原partial15,867,904字节、接续各项及待收副本和256MiB余量，小于8GiB；未扫描旧trace/GGUF。

同测量窗口、指令/PIM数量、binary、config、MMU和64GiB布局的预热对照：warm1为29,564,090周期，warm4为29,582,523周期，增加18,433周期（+0.0623493%）。保留该增加，仅称预热敏感性，不是优化收益或整模型结论。原12项均不得重跑或重复已有审核。

控制器于20:05:35自动进入layer-064-warm4，第53层旧模拟器3459697和SSH52764已退出；新模拟器3460472/start_ticks200473889/CPU6、新SSH56388/CPU2的实际完整命令、cgroup/AS及CIM CreationDate和StartTime分别ticks核对通过，新memfd可执行文件SHA仍与冻结值一致。控制器3457568/start_ticks199898894、InvocationID17f95743b37749929bada41e121e999e保持不变。证据见identity-verification-2009.json、live-check-2009.json、windows-live-2009.json、acceptance-layer053.json与accepted/layer-053-warm4。

剩余第64层及head_tail的4层预热由现有控制器顺序执行；按本项约32.04分钟线性外推全部结束约北京时间21:11，不是保证。最终21:00截止仍不延长，届时只保存已完成及partial/退出。旧严格数值失败、observer部分覆盖、32B全CPU无独立全流比较边界不变；请求/entry周期和不当作净全局周期损失。新结果的GitHub同步状态以publication.json精确HEAD回执为准。


20:16同步尝试：GitHub祖先预检连接443端口失败，未执行本次push。本地已保存、GitHub未同步；publication-twelfth-precheck.json保留原始错误。此前第11项4fc7f112的精确同步仍有效，不能扩大为本次第12项已同步。连接恢复后重新核远端祖先、普通补推及独立ls-remote精确HEAD。


20:20同步恢复：先独立核远端4fc7f112为本地HEAD祖先，再普通push，最终ls-remote精确匹配6f8f1f44fc374dd0168e2bb8faac3011d9d8f9c3。第12项52份小文件已同步，原20:16连接失败回执保留。见publication-recovery2020-precheck.json及publication-recovery2020-case.json。本次回执与追加说明待下一实质阶段提交，不为回执循环提交。20:20现场核对仍为同一第64层模拟器与Windows发送身份、资源合规，无新完成或故障，累计12/14；见identity-verification-2020.json，绝对21:00截止不变。


## 第64层4层预热完成，累计13/14

第64层于北京时间20:37:54正常结束，宿主耗时1939.58秒，模拟器及发送SSH退出0，producer complete；服务端与Windows归一化内容摘要一致。新小证据与31,201,664字节walker的两端SHA通过后，仅执行一次原audit_completed.py：8,101,377条测量指令、476,160条PIM、29,701,306周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,763条walker唯一ID和时间戳交叉通过。27组统计的14,815个原始字段及56项派生比率全部导出。输出SHA为026978350ddd42dfe72a83f64bc6554b078b8dc3f2a79ab91aadf05ebd2a8f63，walker SHA为4afe76fdd68f6faa520d37d9fa9dd0935fa657f57efbe0ab43aee1f0906f736c。

1938份资源样本全部符合守卫：最大任务RSS15,731,900,416字节只观察；最小整机可用45,615,947,776字节、磁盘55,208,181,760字节、swap为0，最大采样间隔1.0047秒，不声称覆盖间隙。收回前预算7,579,644,097字节，包含原保留输入、旧两端walker、原partial15,867,904字节、接续各项及待收副本和256MiB余量，小于8GiB；未扫描旧trace/GGUF。

同测量窗口、指令/PIM数量、binary、config、MMU和64GiB布局的预热对照：warm1为29,696,445周期，warm4为29,701,306周期，增加4,861周期（+0.0163690%）。保留该增加，仅称预热敏感性，不是优化收益或整模型结论。原13项均不得重跑或重复已有审核。

控制器于20:37:55自动进入最后一项head_tail-warm4，第64层旧模拟器3460472和SSH56388已退出；新模拟器3461267/start_ticks200667914/CPU6、新SSH8856/CPU2的实际完整命令、cgroup/AS及CIM CreationDate和StartTime分别ticks核对通过，新memfd可执行文件SHA仍与冻结值一致。控制器3457568/start_ticks199898894、InvocationID17f95743b37749929bada41e121e999e保持不变。证据见identity-verification-2040.json、live-check-2040.json、windows-live-2040.json、acceptance-layer064.json与accepted/layer-064-warm4。

仅剩head_tail的4层预热，由现有控制器运行；按本项约32.33分钟线性外推最后一项结束约北京时间21:12，head_tail计算构成不同，此估计不是保证。最终21:00截止仍不延长，届时停止计算并保存结果及partial/退出。旧严格数值失败、observer部分覆盖、32B全CPU无独立全流比较边界不变；请求/entry周期和不当作净全局周期损失。新结果的GitHub同步状态以publication.json精确HEAD回执为准。


20:42同步尝试：GitHub远端祖先预检30秒超时，未执行本次push。本地已保存、GitHub未同步；publication-thirteenth-precheck.json保留真实超时。此前第12项6f8f1f44已于20:20精确同步，不能扩大为本次第13项已同步。连接恢复后重新核远端祖先、普通补推及独立ls-remote精确HEAD。


20:50同步复核：远端祖先预检成功（远端6f8f1f44为本地61ccf9dc的祖先），随后普通push在40秒超时。20:52独立ls-remote又因连接GitHub 443失败，远端是否接收本次提交仍未确认；状态保持本地已保存、GitHub同步未核验。保留publication-recovery2050-precheck.json、publication-recovery2050-case.json及publication-after-push-timeout-2051.json，不把超时当作确定未写入或确定成功。20:50同一head_tail与Windows身份、资源均合规，累计13/14，无新实验故障，见identity-verification-2050.json。


## 21:00最终截止：13/14验收完成，本轮已终止

用户授权的最终截止为2026-11-04T13:00:00Z（北京时间21:00），等待、传输、验收均计入，未延长或重置。到期前正在运行head_tail-warm4；最终保留原9项及接续4项，共13个完整ROI基线，最后1项未完成。没有启动新模型、参考、采集、门禁、Oracle、优化矩阵、接续服务或重复审核。

服务端21:00:00.811记录deadline守卫，21:00:01.725保存head_tail失败结果，模拟器退出码-15。退出延迟是原1秒资源检查/进程轮询粒度，未人工延时或发送终止信号。触发样本的整机可用内存50,704,326,656字节、磁盘55,207,350,272字节、swap=0，均满足资源边界；任务RSS10,743,480,320字节仅记录，没有恢复8GiB RAM停机。Windows记录BrokenPipe，发送结果为failed、SSH退出码仍为0，不能据SSH0宣称输入完整。两台主机时钟不同，不用跨主机小数秒推断事件先后。

21:00后现场证实controller、模拟器、Windows waiter/sender/SSH均退出，17737监听消失，transient服务已collect为not-found/inactive。到期前的完整命令/start_ticks/PGID/SID/CPU/cgroup及Windows命令/CIM/StartTime分别ticks与此前身份逐项一致。没有根据PID盲目终止进程，也未影响其他任务。xfy可读journal只包含本用户调用，系统管理器日志不可见；该限制如实保留。

最后输入进度文件为27,900,000/42,846,727条，仅表示最后一次已记录的发送进度，不是服务端处理/退休量或最终精确传输量。head_tail的producer/output/observer/metrics均未形成；新walker文件为空0字节，只保存尺寸，没有复制或hash该partial。原17:32 partial及全部once/旧失败记录仍保留。没有在截止后运行新的实验审核，也不把本项计入性能结果。

[最终结果索引](FINAL_RESULTS.json)、[汇总CSV](FINAL_RESULTS.csv)、[退出身份与触发证据](final-exit-verification.json)、[两端小证据清单](deadline-evidence/collection.json)已保存。以下是已经验收的同64GiB布局基线；warm1/warm4差异只表示预热敏感性，不是PIM优化收益：

| 窗口 | warm1周期 | warm4周期 | warm4相对warm1 |
|---|---:|---:|---:|
| entry | 1,950,603 | 1,943,051 | -0.3871623% |
| layer-001 | 29,643,679 | 29,554,000 | -0.3025232% |
| layer-011 | 29,559,280 | 29,571,066 | +0.0398724% |
| layer-032 | 29,556,527 | 29,573,231 | +0.0565154% |
| layer-053 | 29,564,090 | 29,582,523 | +0.0623493% |
| layer-064 | 29,696,445 | 29,701,306 | +0.0163690% |
| head_tail | 48,109,201 | 未完成 | 不作比较 |

已验收项的完整原始字段、派生率和observer统计保持各自既有export目录，汇总索引逐项指向原结果及原审核回执；没有重新审核或重放。第13项为8,101,377条测量指令、476,160 PIM、29,701,306周期，原详细验收仍见acceptance-layer064.json。head_tail-warm4没有完整结果，不能用其他窗口填补，也不据此给出全模型时延。

模型、真实指令/地址输入、固定teacher/选层/测量窗口及64GiB布局沿用本轮冻结合同，收尾没有重采或重新扫描/hash旧trace/GGUF。固定模拟器081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3、config887c788e13333d911202d874f51e4319b7a3ab5ee0022162c4021cf78fc982a2、MMU2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2、布局094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81未改。已验收capture来源回执SHA为b3ae245cf268a7d98fabbeba1aa44b2a8c015ba371a541d3f16820aa44abd9b1，只引用既有证据。

结论边界保持：64GiB不与旧32GiB布局算speedup；旧小模型筛选保持通过与严格数值失败分别保存，没有新增32B数值认证。32B全CPU清单没有独立全流比较；observer缺独立output-group、驱逐唯一页/按角色再访、全部资源占用者因果边；请求/entry周期和不等于净全局周期损失。原16K小样本观察器门禁不是全32B独立全流认证。本轮明确终止于13/14，剩余head_tail-warm4未授权继续。

仅保存本任务小日志和回执，密钥/凭据、walker二进制及大输入不提交，CHANGELOG其他8行保持未暂存。普通Git同步须先核远端祖先，再以独立ls-remote精确HEAD为准；此前push超时不等于远端确定失败或成功，最终同步状态以publication.json为准。报告与同步状态保存后删除监测32b-replay-11-4，不关闭或归档聊天。


21:04收尾同步预检连接GitHub 443失败，本地已保存、GitHub未同步核验；publication-final-precheck.json保留错误。此前第13项push曾超时，不能仅凭历史回执判断远端当前HEAD。最终提交及独立精确HEAD结果另存publication.json，不覆盖失败记录。


最终本地提交为cfa01e8d91d57dcee03bf13e7171c81a433bdd34（codex/pim-vecmat-20261028），只含52份本任务小日志/回执，共691,172字节；CHANGELOG其他8行未暂存。21:08独立远端预检仍无法连接GitHub 443，未执行最终push，本地已保存、GitHub未同步。完整回执publication-final-local.json保留；不得将其他聊天的同步说明或旧提交回执当作本提交的精确远端核验。已明确到期终止、两端无任务残留，报告和同步状态均已保存，按授权删除监测，保留聊天与历史文件。


2026-11-04 21:26新指令接续：用户要求“继续实验”，仅补原head_tail-warm4。旧21:00到期结论、13项验收与once/partial保持；新独立cont2的准备、准入和状态见../qwen32b-replay-finalcase-20261104/MONITOR.md。不得启动本目录旧程序。
