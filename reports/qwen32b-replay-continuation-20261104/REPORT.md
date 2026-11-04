# 32B / 64 GiB 基线：原截止后的五项接续

截至北京时间 17:47，原 14 项中 9 项已独立验收；剩余 5 项已部署到独立接续目录，等待用户本人 sudo 认证。尚未把部署或等待状态算作新重放已启动。最终截止仍为 2026-11-04T13:00:00Z（北京时间 21:00），等待和验收都计入。

用户已明确“允许剩余项目接续到21:00”。接续只包含 layer-011-warm4、layer-032-warm4、layer-053-warm4、layer-064-warm4、head_tail-warm4；原 9 项 validated 结果与 independent-audit 保留，不重复模拟或审核。此轮复用已验收输入，不运行模型、CPU 参考、采集、旧门禁、Oracle 或优化矩阵。

## 原服务按原截止退出

原服务在 17:32:00.860 触发 deadline 守卫，未完成的 layer-011-warm4 在 17:32:01.815 保存失败，模拟器返回 -15。Windows 发送器的 BrokenPipe 是该次截止关闭连接后的结果；两端实际任务进程和原监听端口均已退出。触发时主机可用内存 50,547,212,288 字节、磁盘可用 54,228,492,288 字节、交换为 0，没有触发内存或磁盘不足。

原 partial 和失败不覆盖。18 份小证据已保存并核对服务端摘要，原 partial walker 15,867,904 字节只读取尺寸，保留在服务器且不作为完整结果。详见原报告目录的 deadline-server-1732.json、deadline-windows-1732.json、deadline-evidence/collection.json。接续不是进程检查点恢复；仅对尚未 validated 的原定项从其原定预热起点执行，原失败证据仍保留。

## 接续准入修正及部署

首次准备在写目录前拒绝，因为服务器时钟领先 Windows 约 0.31 秒，原准入把跨主机时间差误判为“未来现场”。修正后以本机收到有 30 秒超时约束的实时 SSH 回执时刻核对新鲜度，服务器本机准入仍用同机时间。绝对截止、资源、身份、原 deadline 证据和已完成项剔除条件均未放宽。原拒绝与三次时差观测保留；25 项离线检查通过，属于控制脚本测试，不是重放性能测试。

接续准备随后仅部署原未完成的 5 个完整冻结 job；11 份小文件已独立核对两端 SHA。模拟器 SHA256 仍为 `081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3`，验收器仍为 `233a12f9b460865460bedc55dffc343b2b0f4642f905ff30e89d76d0d16ba372`。源码及生成脚本 SHA 在原目录 continuation-freshness-validation.json；本目录 deployment-independent-check.json 保存独立核验。没有重新编译或扫描旧模型、trace。

17:38 非交互启动返回 `sudo: interactive authentication is required`，服务未启动。17:39 唯一 Hidden waiter 已启动并核验 CPU2、完整命令、CIM CreationDate 和 StartTime；等待合法系统服务后自动只启动一个发送器。首次 PowerShell 认证入口未保持 SSH 子进程；17:46 改用直接打开生成的 CMD 入口，实际 SSH 子进程已核对，等用户本人输入密码。只重开认证入口，没有重启 waiter 或部署程序。回执见 service-start-noninteractive.json、waiter-launch.json、waiter-identity.json、auth-window-reopen1.json。

## 不变的范围与统计口径

接续系统服务为 `pim-qwen32b-replay-cont1-20261104.service`，服务器根为 `/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-cont1`，使用普通用户 xfy 和 system.slice。CPU6 模拟器、CPU2 输入，memory.high/max=max，RSS 只观察；swap.max/current 与 VmSwap 必须为 0，AS128GiB，整机可用内存与磁盘均至少 32GiB，队列小于 16MiB。没有恢复任务或 Windows 的 8GiB RAM 停机条件。

只有 result validated、producer complete、模拟器退出 0 后，才收回新小证据及预算内 walker，核对两端 SHA，执行一次独立审核并完整导出字段。预算必须计入原 partial walker、原已保留数据及新数据的两端副本，累计小于 8GiB；服务器不落完整 trace，块不超过 128MiB。

64GiB 布局只能在同布局内比较，不能与旧 32GiB 基线计算 speedup。入口和第1层已有的预热配对差异分别为 -0.3872% 和 -0.3025%，只表示预热敏感性。observer 仍缺独立 output-group 聚合、驱逐唯一页/按角色再访和全部资源占用者因果边；请求延迟和 entry-cycles 不能等同于全局周期损失。旧小模型筛选保持通过、严格数值失败保留；32B 全 CPU 清单没有独立全流比较结论。

本次修改与新现场目前本地保存，后续 GitHub 状态以 publication.json 的普通 push 和独立精确 HEAD 核验为准。原 9 项内容提交 `612217af26a89acbade8005f301b7434b2fad7e9` 已于 17:09 独立核验同步。


17:57现场更正：17:50的认证连接现已结束。sudo日志确认同一认证进程3380736在17:51:39报告“conversation failed”和“auth could not identify password”，不能解释为用户输错密码。新服务仍not-found，controller.once/listener/运行失败均不存在，服务未曾启动；Windows无发送器或认证SSH残留，唯一waiter仍为原命令及双时间戳、CPU2。见authentication-ended-1756.json、windows-live-1755.json、identity-verification-1757.json。下一步由用户在自己的终端运行本目录start-continuation.cmd并完成sudo，原等待助手保持唯一，不重新部署或询问实验授权。原21:00截止不变，不能承诺等待后仍能做完5项。

17:55普通push后独立ls-remote精确匹配8f5cb9fcd5e64d37753932900fc9c79502f98fd4，原截止证据、接续修正及部署记录已同步。此次认证结束的新现场另按publication回执同步，不能把旧17:50等待连接当成当前状态。


18:00后同步追加：认证结束的新证据在远端祖先预检时遇到GitHub连接30秒超时，未执行该次push；本地已保存、GitHub未同步。此前8f5cb9fc内容仍是已独立核验的同步状态，不能据此声称后续认证证据也已同步。新失败回执publication-authentication-precheck-failed.json保留，连接恢复后先核远端关系再普通补推。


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
