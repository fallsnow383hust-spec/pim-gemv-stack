# 2026-11-04：32B基线第十三项独立验收

用户目标仍是固定14项32B/64GiB真实输入baseline及完整指标，不追加模型、参考、采集、门禁、Oracle或优化矩阵。此前第12项已同步6f8f1f44fc374dd0168e2bb8faac3011d9d8f9c3；本次由同一控制器自动完成下一项，只收回和离线验收，没有修改运行源码或配置，没有重跑已完成结果。

模型来源、固定输入与窗口沿用本轮AUTHORIZATION/settings/jobs。模拟器SHA256为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，MMU为2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2，config为887c788e13333d911202d874f51e4319b7a3ab5ee0022162c4021cf78fc982a2，64GiB布局为094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81，审核器为2eeaf15cb16dc435c464b347b24378edfa92b3d306660b9ed19bb12694e0c67e；完整job及输入摘要见收回文件。system.slice/xfy、CPU6模拟器/CPU2输入、AS128GiB、memory.high/max=max及swap0约束不变，不设置固定RSS或Windows RAM停机门槛。

## 第64层4层预热完成，累计13/14

第64层于北京时间20:37:54正常结束，宿主耗时1939.58秒，模拟器及发送SSH退出0，producer complete；服务端与Windows归一化内容摘要一致。新小证据与31,201,664字节walker的两端SHA通过后，仅执行一次原audit_completed.py：8,101,377条测量指令、476,160条PIM、29,701,306周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,763条walker唯一ID和时间戳交叉通过。27组统计的14,815个原始字段及56项派生比率全部导出。输出SHA为026978350ddd42dfe72a83f64bc6554b078b8dc3f2a79ab91aadf05ebd2a8f63，walker SHA为4afe76fdd68f6faa520d37d9fa9dd0935fa657f57efbe0ab43aee1f0906f736c。

1938份资源样本全部符合守卫：最大任务RSS15,731,900,416字节只观察；最小整机可用45,615,947,776字节、磁盘55,208,181,760字节、swap为0，最大采样间隔1.0047秒，不声称覆盖间隙。收回前预算7,579,644,097字节，包含原保留输入、旧两端walker、原partial15,867,904字节、接续各项及待收副本和256MiB余量，小于8GiB；未扫描旧trace/GGUF。

同测量窗口、指令/PIM数量、binary、config、MMU和64GiB布局的预热对照：warm1为29,696,445周期，warm4为29,701,306周期，增加4,861周期（+0.0163690%）。保留该增加，仅称预热敏感性，不是优化收益或整模型结论。原13项均不得重跑或重复已有审核。

控制器于20:37:55自动进入最后一项head_tail-warm4，第64层旧模拟器3460472和SSH56388已退出；新模拟器3461267/start_ticks200667914/CPU6、新SSH8856/CPU2的实际完整命令、cgroup/AS及CIM CreationDate和StartTime分别ticks核对通过，新memfd可执行文件SHA仍与冻结值一致。控制器3457568/start_ticks199898894、InvocationID17f95743b37749929bada41e121e999e保持不变。证据见identity-verification-2040.json、live-check-2040.json、windows-live-2040.json、acceptance-layer064.json与accepted/layer-064-warm4。

仅剩head_tail的4层预热，由现有控制器运行；按本项约32.33分钟线性外推最后一项结束约北京时间21:12，head_tail计算构成不同，此估计不是保证。最终21:00截止仍不延长，届时停止计算并保存结果及partial/退出。旧严格数值失败、observer部分覆盖、32B全CPU无独立全流比较边界不变；请求/entry周期和不当作净全局周期损失。新结果的GitHub同步状态以publication.json精确HEAD回执为准。

本次是完整预定ROI结果，原16K短窗观察器门禁证据不扩大到全32B独立全流对照。保留原17:32截止partial、历史故障和小模型严格数值失败；本项无新实验失败。64GiB不能与旧32GiB计算speedup。缺独立output-group、驱逐唯一页/按角色再访、全部资源占用者因果边，不重新重放补不存在证据。

[完整结果](../../reports/qwen32b-replay-continuation-20261104/acceptance-layer064.json) · [独立审核](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-064-warm4/independent-audit.json) · [全部计数](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-064-warm4/export/all-counters.csv) · [预热配对](../../reports/qwen32b-replay-continuation-20261104/warmup-comparison-layer-064.json)

本次小日志与结果按codex/pim-vecmat-20261028普通commit/push同步，先核远端祖先，独立ls-remote精确HEAD才称同步。密钥、walker二进制、大输入和CHANGELOG其他8行不提交；本地回执不循环单独提交。


20:42同步尝试：GitHub远端祖先预检30秒超时，未执行本次push。本地已保存、GitHub未同步；publication-thirteenth-precheck.json保留真实超时。此前第12项6f8f1f44已于20:20精确同步，不能扩大为本次第13项已同步。连接恢复后重新核远端祖先、普通补推及独立ls-remote精确HEAD。


20:50同步复核：远端祖先预检成功（远端6f8f1f44为本地61ccf9dc的祖先），随后普通push在40秒超时。20:52独立ls-remote又因连接GitHub 443失败，远端是否接收本次提交仍未确认；状态保持本地已保存、GitHub同步未核验。保留publication-recovery2050-precheck.json、publication-recovery2050-case.json及publication-after-push-timeout-2051.json，不把超时当作确定未写入或确定成功。20:50同一head_tail与Windows身份、资源均合规，累计13/14，无新实验故障，见identity-verification-2050.json。
