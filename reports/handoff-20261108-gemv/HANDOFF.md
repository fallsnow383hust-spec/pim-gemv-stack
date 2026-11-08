# GEMV/PIM精简交接 — 2026-11-08

用户要将本聊天移植到新窗口，已要求减少重复心跳造成的上下文占用。本包新增，不覆盖11月6日旧交接；旧包的“待续/正在运行/每十分钟”文字已不能代表本轮32B现状。

仓库C:/pim_gemv；主分支codex/pim-vecmat-20261028；来源聊天01a1afe0-69a9-7f33-b14f-0bd28fc836b7。时间均为北京时间，除非标明UTC。本次整理只读本地证据，没有重新探测服务器。

## 当前结论

| 路线 | 已确认记录 | 新窗口处理 |
| --- | --- | --- |
| 32B/64GiB基线 | 13/14验收；缺head_tail-warm4，11月6日传输失败收尾 | 保留13项；不自动补跑 |
| 32B六种Oracle | 21/66通过，1失败，44未启动；11月7日18:43失败停批 | 已关闭；不重启或创建监测 |
| 1.7B/7B旧完整模型补测 | 报告21/54，批次已结束 | 与32B及新五级实验分开解释 |
| 1.7B/7B五级页表六Oracle | 本地11月7日检查点0/168、waiting_for_32b_exit；独立服务此前已认证 | 这是旧快照，当前运行/完成/失败未知；如用户继续此路线，先只读核实 |

32B两端无工作进程、服务/cgroup/17741退出的证据时间为11月8日约03:29；它不是对未来状态的保证。唯一32b-oracle监测已有删除回执，本地配置不存在，未归档聊天。新窗口不得把旧心跳当作新的运行授权。

## 32B结果与失败

21项包括第1/11/32层warm1各六种，第53层warm1的L1/STLB/PWC；具体周期和配对收益见RESULTS_BRIEF.md或snapshots/oracle-results.json。L1/STLB约减少6%–7%周期，PWC在这些ROI中收益很小；不能外推整模型或相加干预收益。原始完整结果仍在reports/qwen32b-oracle-20261107/RESULTS.json与accepted/<case>/。

第22项layer-053-warm1--pte_l1d读取输入遇EOF，同一存活case在限时内未能重连，原控制器自动终止模拟器（退出-15）并退出。25,311资源样本无违规；不是到期或内存守卫触发，也没有足够证据判断Windows发送器为何断线。不能归因为Oracle性能/数值失败，不能把partial算通过。已验收项的audit/acceptance/export有效，禁止重做audit或回放。

本批同64GiB冻结布局，不用旧32GiB分母；各自ROI、窗口和预热配对。全程计数与测量窗分报，walk/request周期和不等于净全局损失。未完成32B全CPU全流独立比较或严格数值认证，原observer缺口仍保留。旧30–36小时仅启动时调度估计，已不能表示本失败批次的完成时间。

## 独立侧边路线与聊天入口

五级页表报告在reports/pt5-oracle-20261107/REPORT.md；检查点在同目录CHECKPOINT.json。新五级baseline+六种Oracle共168项，CROSS的MSHR参数，代表层而非完整模型。旧四级结果不能作其收益分母。原独立服务pim-pt5-oracle-20261107.service，原绝对截止11月10日14:10:38.997187，不能重置。历史PID不是存活证明；本次没有操作它。启动发布回执记独立分支codex/pt5-oracle-20261107、c1a058f17823f2f58d319f55b31924bb13391921，非本次远端重验。

用户所称“侧边聊天”是当前窗口右侧Side Chat，不是左侧version5。此前普通聊天列表未唯一定位该侧聊，是否隐藏或恢复失败尚未确认，不能宣称其已删除。version5是旧32B主聊天。迁移资料不意味着关闭、归档、删除聊天；本次也不自动创建新聊天。

## 接管和约束

1. 首轮只读本文件、CHANGELOG顶部和需要的最新dated log。不要重新读所有心跳、整个历史REPORT或旧大输入。新消息若改变范围，以用户最新明确指示为准。
2. 固定约束在reports/qwen32b-oracle-20261107/MONITOR.md；已关闭的短状态在MONITOR_STATUS.json。模板HEARTBEAT_BRIEF.txt仅252字，未激活任何监测。压缩后规则缺失时行动前补读，不能把减字当作省略核验。
3. 原32B单路、模拟CPU6/输入审核CPU2、swap0、AS128GiB、运行整机内存/磁盘保留32GiB、启动50GiB三读、保留数据总预算<8GiB等边界不变。无新授权不prepare/deploy/auth/start/send、不重跑、不扩资源、不扫描/hash模型或大trace，不读或提交密钥。
4. 如果后续获准处理运行任务，核现场完整身份，按running/validated分支；查询失败不能当退出。完整原始证据存文件，模型只接收摘要及异常，已有验收不重复执行。此前要求每小时检测，不据此自行重新建立已经删除的监测。
5. 分支主线为codex/pim-vecmat-20261028。共享工作区有其他任务改动，CHANGELOG也有其他未暂存片段；只暂存明确属于本次的内容。普通commit/push，先核远端祖先，再独立ls-remote精确确认；不强推、不擅自合并其他分支。

## 证据与发布

- 32B失败/退出：docs/change-log/2026-11-08-qwen32b-oracle-transport-failure-close.md；reports/qwen32b-oracle-20261107/failure-close-20261108/verification.json及summary.json。
- 32B结果已同步提交0303bfa3bed70c418cede1172c10755f7d4bb822；精简模板已同步be1fef9814b25779b5f8d97048f6e8e46e6c5110，均有独立远端核验回执。本次迁移提交另见本目录publication.json。
- GitHub入口见GITHUB_PATHS.md。snapshots仅为明确列出的本地小文件副本，逐文件来源和SHA见ARCHIVE_MANIFEST.json。
- ZIP为小文件迁移包，不包含模型、trace/walker、凭据、完整聊天或完整验收目录，不能据此重建或运行实验。SHA256SUMS.txt校验内容及ZIP；发布回执在打包后生成，单独保存在目录旁，不声称已装入ZIP。

接管后的第一步是简要报告“32B已收尾、五级路线需核现状、等待用户选择下一步”。无需为迁移重新认证、启动、停止进程或自动恢复监测。
