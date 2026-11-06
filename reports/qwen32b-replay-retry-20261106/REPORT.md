# 32B 最后一项接续，2026-11-06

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
