# 2026-11-04：32B基线第十二项独立验收

用户目标仍是固定14项32B/64GiB真实输入baseline及完整指标，不追加模型、参考、采集、门禁、Oracle或优化矩阵。此前第11项已同步4fc7f11222e4979816c9a68afb494836718267d9；本次由同一控制器自动完成下一项，只收回和离线验收，没有修改运行源码或配置，没有重跑已完成结果。

模型来源、固定输入与窗口沿用本轮AUTHORIZATION/settings/jobs。模拟器SHA256为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，MMU为2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2，config为887c788e13333d911202d874f51e4319b7a3ab5ee0022162c4021cf78fc982a2，64GiB布局为094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81，审核器为2eeaf15cb16dc435c464b347b24378edfa92b3d306660b9ed19bb12694e0c67e；完整job及输入摘要见收回文件。

## 第53层4层预热完成，累计12/14

第53层于北京时间20:05:34正常结束，宿主耗时1922.57秒，模拟器及发送SSH退出0，producer complete；服务端与Windows归一化内容摘要一致。新小证据与31,202,944字节walker的两端SHA通过后，仅执行一次原audit_completed.py：8,094,371条测量指令、476,160条PIM、29,582,523周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,773条walker唯一ID和时间戳交叉通过。27组统计的14,815个原始字段及56项派生比率全部导出。输出SHA为2bb3685efa4be0415384362fefba1e4046b0fc52794bb6613304f55a045e3eeb，walker SHA为b3a7505178f25a8e442f8bf49c4429736b3a8a9e4003aef802f408cf54458285。

1921份资源样本全部符合守卫：最大任务RSS16,395,436,032字节只观察；最小整机可用44,912,128,000字节、磁盘55,240,839,168字节、swap为0，最大采样间隔1.0053秒，不声称覆盖间隙。收回前预算7,517,240,769字节，包含原保留输入、旧两端walker、原partial15,867,904字节、接续各项及待收副本和256MiB余量，小于8GiB；未扫描旧trace/GGUF。

同测量窗口、指令/PIM数量、binary、config、MMU和64GiB布局的预热对照：warm1为29,564,090周期，warm4为29,582,523周期，增加18,433周期（+0.0623493%）。保留该增加，仅称预热敏感性，不是优化收益或整模型结论。原12项均不得重跑或重复已有审核。

控制器于20:05:35自动进入layer-064-warm4，第53层旧模拟器3459697和SSH52764已退出；新模拟器3460472/start_ticks200473889/CPU6、新SSH56388/CPU2的实际完整命令、cgroup/AS及CIM CreationDate和StartTime分别ticks核对通过，新memfd可执行文件SHA仍与冻结值一致。控制器3457568/start_ticks199898894、InvocationID17f95743b37749929bada41e121e999e保持不变。证据见identity-verification-2009.json、live-check-2009.json、windows-live-2009.json、acceptance-layer053.json与accepted/layer-053-warm4。

剩余第64层及head_tail的4层预热由现有控制器顺序执行；按本项约32.04分钟线性外推全部结束约北京时间21:11，不是保证。最终21:00截止仍不延长，届时只保存已完成及partial/退出。旧严格数值失败、observer部分覆盖、32B全CPU无独立全流比较边界不变；请求/entry周期和不当作净全局周期损失。新结果的GitHub同步状态以publication.json精确HEAD回执为准。

本次是完整预定ROI结果，原16K短窗观察器门禁证据不扩大到全32B独立全流对照。保留原17:32截止partial、历史故障和小模型严格数值失败；本项无新实验失败。64GiB不能与旧32GiB计算speedup。缺独立output-group、驱逐唯一页/按角色再访、全部资源占用者因果边，不重新重放补不存在证据。

[完整结果](../../reports/qwen32b-replay-continuation-20261104/acceptance-layer053.json) · [独立审核](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-053-warm4/independent-audit.json) · [全部计数](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-053-warm4/export/all-counters.csv) · [预热配对](../../reports/qwen32b-replay-continuation-20261104/warmup-comparison-layer-053.json)

本次小日志与结果按codex/pim-vecmat-20261028普通commit/push同步，先核远端祖先，独立ls-remote精确HEAD才称同步。密钥、walker二进制、大输入和CHANGELOG其他8行不提交。


20:16同步尝试：GitHub祖先预检连接443端口失败，未执行本次push。本地已保存、GitHub未同步；publication-twelfth-precheck.json保留原始错误。此前第11项4fc7f112的精确同步仍有效，不能扩大为本次第12项已同步。连接恢复后重新核远端祖先、普通补推及独立ls-remote精确HEAD。


20:20同步恢复：先独立核远端4fc7f112为本地HEAD祖先，再普通push，最终ls-remote精确匹配6f8f1f44fc374dd0168e2bb8faac3011d9d8f9c3。第12项52份小文件已同步，原20:16连接失败回执保留。见publication-recovery2020-precheck.json及publication-recovery2020-case.json。本次回执与追加说明待下一实质阶段提交，不为回执循环提交。20:20现场核对仍为同一第64层模拟器与Windows发送身份、资源合规，无新完成或故障，累计12/14；见identity-verification-2020.json，绝对21:00截止不变。
