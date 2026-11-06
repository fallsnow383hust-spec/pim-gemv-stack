# 32B 最后一项接续，2026-11-06

## 2026-11-06 16:19 最终收尾：输入EOF，两端工作进程退出

原控制器16:18:18自行检测sender closed before frame completion，执行原有失败清理，模拟器退出-15；16:18:43服务器无本任务进程/17740连接，16:19:15Windows成功CIM核验无工作进程，仅空认证CMD保留。此前被拒绝的终止脚本从未执行，停止确认已无必要。全部2780资源样本无内存/磁盘/swap违规；无producer/output/observer，walker0B，仍13/14。此次单次授权尝试已失败，不自动重跑。唯一监测32b已删除，聊天未归档。见[最终日志](../../docs/change-log/2026-11-06-qwen32b-transport-failure-close.md)及failure-final-1618/verification.json。以下为历史记录。

## 2026-11-06 16:08 继承聊天接管：发送失败、服务器尚待退出

唯一32b十分钟监测已迁至继承聊天01a1afe0-69a9-7f33-b14f-0bd28fc836b7。16:02:13发送器BrokenPipe，SSH255且报告Connection reset；正式结果仍13/14。16:08:54原控制器和模拟器身份、实际memfd SHA及资源核验通过，但模拟器在等待输入，无producer/result/output/observer，walker0B。2218资源样本无运行守卫违规，连接重置的根因未确定。Windows发送/转发均退出，仅原认证空CMD保留。

自动审批拒绝身份限定终止操作，终止未执行，用户确认待回复；监测继续只读，原17:31:55.609566截止不变，不自动重试。详细证据及待办见[接管失败日志](../../docs/change-log/2026-11-06-qwen32b-takeover-transport-failure.md)与failure-evidence-takeover/verification.json。以下段落为历史记录。

## 2026-11-06 15:39追加：最后一项已开始运行

已部署11份小文件并独立核两端SHA，预算7,848,079,553B小于8GiB（包括原输入、旧两端walker、新两端256MiB及额外256MiB）。本人认证后服务实际启动北京时间15:31:55.609565，绝对截止17:31:55.609565，InvocationID d29b75dabc3c4d64a9928fb99e55ae76。认证后三次可用内存均约58GiB，swap0。

最初Windows发送子进程在导入stream_native之前失败：新session子目录多一层，但ROOT仍取parents[2]。未读取输入，无sender.once，服务端没有runs/active/result/失败和模拟器。保留原send.py、manifest、stderr、entry-failure和dispatch.once；只将路径定位改为parents[3]并更新对应sender摘要，两端独立复核，补充真实session导入测试。控制器、作业、设置、重放/发送主体不变，服务未重启、截止不重置。向同一等待服务首次正式派发，模拟器现在已运行；不是重跑失败的性能case。首次发送器启动回执写入又遇PowerShell布尔值语法错误，仅重新读取实际进程保存回执，没有再启动进程。

15:38现场核验：控制器3878625/start_ticks216111941/CPU2；模拟器3880134/start_ticks216145255/CPU6，实际memfd SHA为冻结081e0425…55da3，cgroup/AS128GiB/swap0符合。Windows sender59888、SSH39984均完整命令与CreationDate/StartTime双ticks核验CPU2。PID仅定位，后续以实际完整身份为准。见identity-verification-start.json、windows-live-start.json、sender-path-fix.json。阶段仍13/14，不以emitted替代退休或完成。旧段落是准备时的历史。


用户在获知11月5日整机内存守卫停止后明确要求“继续跑”。本轮仅补 `head_tail-warm4`，已独立验收13项保持不变。沿用认证成功后的新系统服务实际启动起最多7200秒，含传输和验收；等待资源及认证期间尚未启动计时。一次新正式尝试，若失败不自动重试或重置时间。

当前为**等待服务器启动余量，13/14**。新根尚未创建、系统服务 not-found，两端无旧任务工作进程；上次失败、once与三份小证据两端SHA独立相符。最新三次可用内存约46.08、46.11、45.20 GiB，低于建议的50 GiB，磁盘约43.89 GiB。没有部署、认证窗口、发送器或新性能数据。

本次把原来只读建议变为实际启动准入：部署前、本人认证后均检查三次可用内存，相隔10秒，均须至少50GiB。该值依据已验收13项的15.80GiB峰值，加32GiB运行保留线及2GiB波动量向上取整。历史峰值不保证新作业内存恒定；不改变32GiB运行保留线，不恢复任务或Windows的8GiB RAM配额，不动其他项目。认证后的检查不合格便不启动新服务。

源码 `experiments/qwen32b-replay/prepare_retry_20261106.py` 复用已验收的 prepare_activated/activation_contract，隔离新命名空间，增加对11月5日故障及退出的核验。冻结重放/发送主体逐字一致、原2小时systemd上限/32GiB运行线/无固定任务RAM配额通过离线检查，并测试50GiB准入及磁盘边界拒绝。离线检查不是正式实验。

新服务 `pim-qwen32b-retry-20261106.service`，根 `/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-retry-20261106-v1`，端口17740；部署后本地文件位于本目录 `session/`。模拟器SHA `081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3`，settings SHA `bd0a252848eb9d8086088c267ee2083d1de4f623537bdc6774657d796b9a2482`，jobs SHA `1eaa326fb3f762eedfc12d8917d3bf12cdad88a88d920ac02b00892d7072514b`。未读取旧模型/大trace，不重采。

下一步：余量满足后仅一次准备并独立核对新部署摘要，确认没有已有服务/once/发送/认证；必要本人sudo认证后自动启动唯一发送器。按本聊天已授权每10分钟跟进。真实完成后核正常结果与退出、两端SHA、累计walker预算、一次独立审核及全部统计导出，完成或明确失败收尾删除监测。原13项不重放；新结果只与同64GiB布局比较预热敏感性，旧32GiB不能用于加速比；旧数值失败与observer覆盖缺口保留。

## 2026-11-06 15:44 同步回执

本轮启动及路径修复证据已本地提交 fc49be1200e26eb2d646d91b108525e8706a5797。远端祖先预检通过后普通 push 45 秒超时，独立 ls-remote 随后因 GitHub 443 连接失败无法确认远端；本地已保存、GitHub 同步未核验。详见 publication-running.json。保留真实网络失败，恢复后先查远端再决定是否补推；本回执随下一实质阶段提交，不循环提交。唯一监测 32b 已更新为本轮实际运行状态与原 17:31:55.609566 截止。

## 2026-11-06 15:58 同步恢复

网络恢复后核验远端1acff361为本地祖先，普通补推成功，独立ls-remote精确匹配fc49be1200e26eb2d646d91b108525e8706a5797。启动/修复记录已同步至codex/pim-vecmat-20261028；回执publication-recovery1558.json，旧超时与连接失败证据保留。15:58两端完整身份及原截止复核通过，无新故障或结果，仍13/14；资源swap0、主机可用约48.07GiB、磁盘约44.25GiB。输入23500000/42846727只是传输量，不是退休或完成比例。见identity-verification-1558.json及windows-live-1558.json。本地监测及同步回执在下一实质阶段提交，不循环单独提交。

## 2026-11-06 16:16 接管提交与同步失败

本任务38个小文件已提交492779b133cd67763d38f5dbb445c8ce104962ae，分支codex/pim-vecmat-20261028；暂存清单及CHANGELOG仅本条4行已核对，其他8行仍在工作区。GitHub第一次预检45秒超时且连接重置，第二次15秒限时检查也未连接成功，均未进入push。**本地已保存、GitHub未同步**，见publication-takeover.json和publication-takeover-recheck.json。监测继续只读等待残留退出/用户确认，并在网络恢复后先核远端祖先再普通补推，独立核对精确HEAD；旧fc49be12的同步成功不代表本次新提交已同步。此回执随下一实质收尾记录提交，不循环为回执制造提交。
