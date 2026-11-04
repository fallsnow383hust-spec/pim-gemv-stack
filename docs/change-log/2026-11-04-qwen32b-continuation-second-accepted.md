# 2026-11-04：32B基线第十一项独立验收

用户目标仍是固定14项32B/64GiB真实输入baseline及完整指标，不追加模型、参考、采集、门禁、Oracle或优化矩阵。此前第10项已同步d5e35cfe0072cbaaeec27a021e7c058a4d2fb058；本次由同一控制器自动完成下一项，只收回和离线验收，没有修改运行源码或配置，没有重跑已完成结果。

模型来源、固定输入与窗口沿用本轮AUTHORIZATION/settings/jobs。模拟器SHA256为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，MMU为2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2，config为887c788e13333d911202d874f51e4319b7a3ab5ee0022162c4021cf78fc982a2，64GiB布局为094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81，审核器为2eeaf15cb16dc435c464b347b24378edfa92b3d306660b9ed19bb12694e0c67e；完整job及输入摘要见收回文件。


## 第32层4层预热完成，累计11/14

第32层于北京时间19:33:31正常结束，宿主耗时1919.57秒，模拟器及发送SSH退出0，producer complete；服务端与Windows归一化内容摘要一致。新小证据与31,197,056字节walker的两端SHA通过后，仅执行一次原audit_completed.py：8,094,371条测量指令、476,160条PIM、29,573,231周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,727条walker唯一ID和时间戳交叉通过。27组统计的14,815个原始字段及56项派生比率全部导出。输出SHA为faa77f115819809eb8d9f52c21e1fd2a542cc702b1c3a99418f3100512061674，walker SHA为25bb23716ca47cbf767dfeaadf317d84dca10a5916b03b5cb3c1b060a9480366。

1918份资源样本全部符合守卫：最大任务RSS16,180,817,920字节只观察；最小整机可用45,344,370,688字节、磁盘55,273,889,792字节、swap为0，最大采样间隔1.0053秒，不声称覆盖间隙。收回前预算7,454,834,881字节，包含原保留输入、旧两端walker、原partial15,867,904字节、接续各项及待收副本和256MiB余量，小于8GiB；未扫描旧trace/GGUF。

同测量窗口、指令/PIM数量、binary、config、MMU和64GiB布局的预热对照：warm1为29,556,527周期，warm4为29,573,231周期，增加16,704周期（+0.0565154%）。保留该增加，仅称预热敏感性，不是优化收益或整模型结论。原11项均不得重跑或重复已有审核。

控制器自动进入layer-053-warm4，第32层旧模拟器3458726和SSH52820已退出；新模拟器3459697/start_ticks200281582/CPU6、新SSH52764/CPU2的实际完整命令、cgroup/AS及CIM CreationDate和StartTime分别ticks核对通过，新memfd可执行文件SHA仍与冻结值一致。控制器3457568/start_ticks199898894、InvocationID17f95743b37749929bada41e121e999e保持不变。证据见identity-verification-1939.json、live-check-1939.json、windows-live-1939.json、acceptance-layer032.json与accepted/layer-032-warm4。

剩余第53/64层及head_tail的4层预热由现有控制器顺序执行；按本项约31.99分钟线性外推全部结束约北京时间21:11，不是保证。最终21:00截止仍不延长，届时只保存已完成及partial/退出。旧严格数值失败、observer部分覆盖、32B全CPU无独立全流比较边界不变；请求/entry周期和不当作净全局周期损失。新结果的GitHub同步状态以publication.json精确HEAD回执为准。

本次是完整预定ROI结果，原16K短窗观察器门禁证据不扩大到全32B独立全流对照。保留原17:32截止partial、历史故障和小模型严格数值失败；本项无新实验失败。64GiB不能与旧32GiB计算speedup。缺独立output-group、驱逐唯一页/按角色再访、全部资源占用者因果边，不重新重放补不存在证据。

[完整结果](../../reports/qwen32b-replay-continuation-20261104/acceptance-layer032.json) · [独立审核](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-032-warm4/independent-audit.json) · [全部计数](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-032-warm4/export/all-counters.csv) · [预热配对](../../reports/qwen32b-replay-continuation-20261104/warmup-comparison-layer-032.json)

本次小日志与结果按codex/pim-vecmat-20261028普通commit/push同步，先核远端祖先，独立ls-remote精确HEAD才称同步。密钥、walker二进制、大输入和CHANGELOG其他8行不提交。
