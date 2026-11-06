# 2026-11-06：32B最后一项传输失败收尾，仍13/14

## 目标和结果

继承聊天按用户要求接管原head_tail-warm4，并以唯一十分钟监测跟进。16:18:18服务器原控制器自行检测到输入帧未完整接收的EOF，按既有错误分支终止本任务模拟器并退出；模拟器返回-15，运行2450.105秒。16:18:43现场核验服务not-found/inactive、MainPID0、无本任务进程、17740无监听或已建立连接；16:19:15成功CIM查询确认Windows发送/转发/认证工作进程均退出，仅原空认证CMD窗口保留。

**本轮明确失败、两端工作进程已退出，最终仍13/14。** 没有producer complete、output、observer或正式性能验收；本项walker文件0B，留在原服务器目录。没有重复运行原13项，没有启动新尝试或侧边1.7B/7B矩阵。

## 失败链和审批更正

Windows于16:02:13先记录SSH255、Connection reset及发送器BrokenPipe；服务器稍后在`recv(f,n)`返回EOF，错误为`sender closed before frame completion`，触发控制器原有feed失败路径。没有guard-failure文件。现有证据支持输入传输中断，仍不能确定连接重置的网络根因。

上一条日志中“服务器仍有残留、待用户确认停止”是16:08现场，此处追加更正为16:18已自行退出。自动审批曾拒绝身份限定SIGTERM脚本，**该脚本从未执行，也未通过其他路径绕过拒绝**；最终SIGTERM来自运行前已存在的控制器错误处理。因此此前停止确认已无必要，不再等待该确认，不关闭用户认证窗口。

## 来源、版本和资源验收

接管提交`492779b133cd67763d38f5dbb445c8ce104962ae`；原运行代码基线`fc49be1200e26eb2d646d91b108525e8706a5797`，分支`codex/pim-vecmat-20261028`。模型与已验收输入来源不变：Qwen2.5-32B-Instruct revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`。模拟器SHA256 `081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3`；settings `bd0a252848eb9d8086088c267ee2083d1de4f623537bdc6774657d796b9a2482`；jobs `1eaa326fb3f762eedfc12d8917d3bf12cdad88a88d920ac02b00892d7072514b`；运行config `887c788e13333d911202d874f51e4319b7a3ab5ee0022162c4021cf78fc982a2`。结束result中的冻结摘要与此前现场核验一致。没有重新读取、复制或hash模型/大trace；walker仅stat。

全部2780份一秒资源样本逐项核验：整机可用内存最低43.401657GiB、本任务RSS最高14.616158GiB、磁盘可用最低44.168133GiB、swap始终0；资源违规0。仍为system.slice/xfy、输入CPU2/模拟器CPU6、无固定任务RAM上限、AS128GiB；前一完整身份核验及memfd SHA保留。原17:31:55绝对截止没有延长，实际提前失败退出。不能把卸载后systemd默认Result=success当成case通过。

最终小文件从同一次只读快照解码，逐份核对远端摘要、长度及本地落盘SHA；资源、failure、case result、launch、job、config、sim.log及退出证明保存于`reports/qwen32b-replay-retry-20261106/failure-final-1618/`，核验见`verification.json`。原16:08取证和历史失败均保留，不覆盖。此次取证验证不是新的小样本实验或正式性能验收。

## 结论边界与收尾

仍只保留原13项正式基线。head_tail-warm4没有可比较周期，不计算预热收益；旧32GiB与新64GiB不能混用speedup分母。页表布局、地址模型、Oracle、预热/测量窗口和性能基线均未改变。旧严格数值失败、32B全CPU无独立全流比较以及observer覆盖缺口不变。侧边完整模型21/54已停止状态不变。

最终报告和同步状态保存后，唯一监测32b已通过应用工具删除（monitor-deleted.json）；聊天未归档。待办仅为如需再次尝试，先诊断连接中断并取得新的实验授权；当前不自动重试。普通commit/push只涉及本次最终小证据、报告和本条CHANGELOG索引，另外8行和其他工作区修改保留。前两次GitHub预检连接失败导致接管提交尚未同步；最终同步以`publication-close.json`及独立ls-remote为准，失败时明确记录本地已保存、GitHub未同步。
