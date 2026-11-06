# 2026-11-06：32B最后一项在同一认证服务内首次派发

用户先要求“继续跑”，本次在唯一终端本人认证并回复“已输入”。仅补head_tail-warm4，同64GiB布局，旧13项保留。新目录与服务唯一；认证后7200秒从实际系统服务启动算起，含传输与审核。

## 2026-11-06 15:39追加：最后一项已开始运行

已部署11份小文件并独立核两端SHA，预算7,848,079,553B小于8GiB（包括原输入、旧两端walker、新两端256MiB及额外256MiB）。本人认证后服务实际启动北京时间15:31:55.609565，绝对截止17:31:55.609565，InvocationID d29b75dabc3c4d64a9928fb99e55ae76。认证后三次可用内存均约58GiB，swap0。

最初Windows发送子进程在导入stream_native之前失败：新session子目录多一层，但ROOT仍取parents[2]。未读取输入，无sender.once，服务端没有runs/active/result/失败和模拟器。保留原send.py、manifest、stderr、entry-failure和dispatch.once；只将路径定位改为parents[3]并更新对应sender摘要，两端独立复核，补充真实session导入测试。控制器、作业、设置、重放/发送主体不变，服务未重启、截止不重置。向同一等待服务首次正式派发，模拟器现在已运行；不是重跑失败的性能case。首次发送器启动回执写入又遇PowerShell布尔值语法错误，仅重新读取实际进程保存回执，没有再启动进程。

15:38现场核验：控制器3878625/start_ticks216111941/CPU2；模拟器3880134/start_ticks216145255/CPU6，实际memfd SHA为冻结081e0425…55da3，cgroup/AS128GiB/swap0符合。Windows sender59888、SSH39984均完整命令与CreationDate/StartTime双ticks核验CPU2。PID仅定位，后续以实际完整身份为准。见identity-verification-start.json、windows-live-start.json、sender-path-fix.json。阶段仍13/14，不以emitted替代退休或完成。旧段落是准备时的历史。

冻结来源：官方Qwen2.5-32B-Instruct revision 5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd的已验收输入。模拟器SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；settings SHA bd0a252848eb9d8086088c267ee2083d1de4f623537bdc6774657d796b9a2482；jobs SHA1eaa326fb3f762eedfc12d8917d3bf12cdad88a88d920ac02b00892d7072514b。只修路径及启动元数据，未修改算术/时序定义、资源守卫、预热或布局。小检查不等于正式性能结果。

保持system.slice/xfy、无固定RAM配额、swap0、AS128GiB、主机可用32GiB/磁盘32GiB保留线、CPU2/6、队列<16MiB，trace<8GiB/块<=128MiB。迁移交接是15:24快照，新聊天必须读最新CHECKPOINT和唯一32b监测目标，禁止重复启动。后续正常退出和两端validated、SHA、walker预算、一次独立审计及全部统计导出后才能计14/14；到期只保存现场。32B全CPU未独立全流比对，旧数值失败及observer缺口保留；同布局预热差仅敏感性，不与旧32GiB算speedup。

[当前报告](../../reports/qwen32b-replay-retry-20261106/REPORT.md) · [身份和真实memfd核验](../../reports/qwen32b-replay-retry-20261106/identity-verification-start.json) · [路径修正与两端摘要](../../reports/qwen32b-replay-retry-20261106/sender-path-fix.json)
