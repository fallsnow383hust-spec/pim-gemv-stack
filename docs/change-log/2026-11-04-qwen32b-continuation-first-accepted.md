# 2026-11-04：32B接续首项验收，累计10/14

用户目标是完成同一32B真实指令/地址输入的固定14项64GiB baseline，并完整统计可取得的指标；最终截止为北京时间21:00。此处只收回和独立审核新完成的第11层4层预热结果，没有修改实验定义、重新采集、运行模型/参考、旧门禁、Oracle或优化矩阵，旧9项不重跑。

来源仍为已验收28块真实输入及固定job清单，模拟器SHA256为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，MMU为2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2，config为887c788e13333d911202d874f51e4319b7a3ab5ee0022162c4021cf78fc982a2，64GiB布局为094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。原audit_completed.py SHA为2eeaf15cb16dc435c464b347b24378edfa92b3d306660b9ed19bb12694e0c67e；收回后只执行一次，完整导出工具与合同摘要另存在export-tool.json。


## 19:01第十项完成，19:10独立验收通过

layer-011-warm4于19:01:31正常完成，宿主耗时1903.59秒。模拟器与发送SSH均退出0，producer complete，两端归一化内容摘要一致。新小证据与31,200,768字节walker的两端SHA核对后，只执行了一次离线审核：8,094,371条测量指令、476,160条PIM、29,571,066周期；5480行GEMV/轮次/角色计数、45组精确直方图、243,756条walker的唯一ID和时间戳交叉核对通过。27组统计中的14,815个原始字段及56项派生比率全部导出。输出SHA为bb9d62000d69cb93ed131fbe484ad40ddf5b3af746a5c48abb24ccaaddeb4baa。

1902份资源样本均通过：最大任务RSS16,838,893,568字节只观察，最小整机可用44,666,548,224字节、磁盘55,306,887,168字节，swap为0；最大采样间隔1.0052秒，不声称覆盖间隙。收回前保守预算7,392,440,769字节，小于8GiB，包含原保留输入、旧两端walker、原partial15,867,904字节、新服务walker、待收副本与256MiB余量；未扫描旧trace/GGUF。证据见accepted/layer-011-warm4、walker-budget-layer011-1907.json及acceptance-layer011.json。

第11层同测量窗口、指令/PIM数量、binary、config、MMU及64GiB布局的1/4层预热对照为29,559,280与29,571,066周期，增加11,786周期（+0.0398724%）。保留这一增加，只称预热敏感性，不是PIM优化收益。输入完整、性能与旧数值失败仍分报；observer部分覆盖及32B全CPU无独立全流比较的边界不变。

原控制器自动进入layer-032-warm4，当前总计10/14。旧第11层模拟器和SSH已退出；第32层模拟器3458726/start_ticks200089580、CPU6及SSH52820的完整命令、双时间戳、资源均独立核对，新memfd可执行文件SHA仍与冻结值一致。原launch捕获的exec瞬间空cmdline保留，以完整实际身份补证，不重启或重新审核。第32/53/64层及head_tail的4层预热仍由同一控制器顺序执行，禁止重跑已验收项。

按此完成项的31.73分钟及剩余输入条数线性外推，全部结束约21:10；该估计没有把emitted当作退休进度，后续吞吐和验收仍有不确定性。最终授权仍21:00，不延长、不保证剩余4项全完成，到期保存结果及partial。新日志及本项证据的GitHub状态以publication.json精确HEAD回执为准。

收回助手第一次在传输启动前被Windows亲和性WinAPI调用拒绝；以显式64位HANDLE及size_t签名修正本地一次性调用后，CPU2传输成功且摘要一致。没有改变冻结运行脚本、创建失败的传输partial或重放实验，详见collection-helper-note.json。原17:32截止partial及所有历史失败保留。

本项属于完整预定ROI baseline；原16K小门禁只支持观察器在该小样本上的等价性，不扩大为本32B全流独立对照。缺独立output-group聚合、驱逐唯一页/按角色再访、全部资源占用者因果边；请求/entry周期和不等于净全局周期损失。64GiB不能与旧32GiB基线算speedup，旧严格数值失败不变。

[接续报告](../../reports/qwen32b-replay-continuation-20261104/REPORT.md) · [验收摘要](../../reports/qwen32b-replay-continuation-20261104/acceptance-layer011.json) · [独立审核](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-011-warm4/independent-audit.json) · [完整计数](../../reports/qwen32b-replay-continuation-20261104/accepted/layer-011-warm4/export/all-counters.csv) · [预热配对](../../reports/qwen32b-replay-continuation-20261104/warmup-comparison-layer-011.json)

仅本任务小日志/回执按codex/pim-vecmat-20261028普通commit/push同步，walker二进制、秘密和CHANGELOG其他8行不提交。当前新内容本地已保存，最终同步结论以publication.json普通push及独立ls-remote精确HEAD为准。
