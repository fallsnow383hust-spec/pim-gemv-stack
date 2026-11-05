# 32B最后一项：等待助手到时退出，定时跟进已恢复

11月5日收到用户“已输入”和“恢复本轮自动跟进，完成后删除”。北京时间08:10重新查了Windows和服务器的实际状态。验收计数仍是 **13/14**。唯一缺少的 `head_tail-warm4` 没有在11月4日的cont2接续中启动，没有可报告的周期、退休指令或地址翻译统计。

| 检查 | 实际证据 |
| --- | --- |
| Windows等待助手 | 11月4日23:26:02.968（北京时间）记录等待系统服务达到截止并退出；未发现该助手或发送器、传输SSH、审核进程，未产生sender.once。 |
| Windows终端 | 原CMD窗口仍在，完整命令、创建和启动时间与原窗口相符；它没有正在运行的认证SSH。不能由这个窗口或“已输入”推断服务已启动，也不能据此认定密码输入错误。 |
| 系统服务 | cont2单元为not-found/inactive，MainPID=0，无InvocationID，无本任务服务器进程、cgroup成员或17738监听。`controller.once`、listener、active、runs及末项result/producer均不存在。 |
| 自动跟进 | 按用户确认恢复本聊天的单个10分钟监测（ID `32b`），已核对ACTIVE、间隔与聊天归属。沿用“最后一项完成后删除”；定时跟进不会重启过期入口。 |

23:26是当时启动程序选定的保护时间，并非用户给这最后一项指定的两小时期限。它对已结束的cont2仍然有效。本次仅保存现场并恢复跟进，没有重放、重新审核、启动新服务或改动旧截止。原13项验收、之前的失败及partial均保留。

复用的正式任务为同一32B、64GiB布局的基线，4层预热，预热起点1,021,608,739、测量起点1,053,993,229、结束边界1,064,455,466，预期760,320条测量PIM指令；这些是冻结任务清单中的定义，不是本次实测数据。模拟器SHA256仍为 `081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3`。配置、源输入及统计边界均未变，不重新扫描模型或旧轨迹。

待办只涉及最后一项的有效启动时间。已留下一份**尚未执行**的接续安排：新入口仅允许原job，先核对其余13项、旧服务和发送端已经退出；建议从本人认证、受保护系统服务实际启动起计最多2小时，传输和验收计入。预计35–45分钟，沿用原资源守卫。旧入口不可复用或修改截止；未得到新的时间安排时只跟进记录，不启动计算。

来源：[服务器现场](../../reports/qwen32b-replay-finalcase-20261104/after-deadline-server-20261105.json)、[Windows现场](../../reports/qwen32b-replay-finalcase-20261104/after-deadline-windows-20261105.json)、[两端核对](../../reports/qwen32b-replay-finalcase-20261104/after-deadline-verification-20261105.json)、[监测回执](../../reports/qwen32b-replay-finalcase-20261104/monitor-restored-20261105.json)、[待选执行时间安排](../../reports/qwen32b-replay-finalcase-20261104/next-window-proposal-20261105.json)。最新提交与同步结果见本轮publication回执。
