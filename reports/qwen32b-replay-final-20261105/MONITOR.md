# 最后一项的监测交接（2026-11-05）

十分钟监测已于本轮收尾时删除。[删除回执](monitor-removed.json)

**本轮已收尾，结果为 13/14。** 补跑需给运行、收回及验收预留 45 分钟。到北京时间 09:39:26，七轮共 21 次可用内存读数为 40.14–42.60 GiB，每次均低于建议的 50 GiB。最后一项没有补跑，也没有性能结果。原两小时的绝对截止仍为 10:24:26。[收尾回执](scheduling-close.json) · [13 项已验收统计](../qwen32b-replay-continuation-20261104/FINAL_RESULTS.json)

读本目录 AUTHORIZATION.json、REPORT.md、CHECKPOINT.json、activation-window.json、failure-evidence/verification.json、windows-exit.json、publication.json 及最新人类指令。

唯一正式作业 head_tail-warm4 已启动并终止，同一系统服务 InvocationID e74cdb9b46bc4733a8d534cba599e8e9。新根 /home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-final-20261105-v1，单位 pim-qwen32b-final-20261105.service，端口 17739。北京时间 08:24:26.869 至 10:24:26.869，失败不重置。此前13项均不重跑，无此项性能结果。

部署/认证/发送/控制器 once 和本次故障全部保留；禁止重开启动脚本或用户终端、重复部署或审计。32 GiB 是整机可用物理内存保留线；任务与 Windows 无固定 RSS 上限，system.slice/xfy，memory.high/max=max、swap.max/current=0、VmSwap0，AS128 GiB，CPU 2 输入/6 模拟器，磁盘≥32 GiB、队列<16 MiB、保留 trace<8 GiB/块≤128 MiB，不读取旧模型、trace 或会话材料。

用户指定本聊天每十分钟跟进，完成后删除，不归档聊天。不同尝试不能混淆，不凭历史 PID 恢复。当前监测只读：在仍有 45 分钟可用时间时用 finalcase_headroom.py 读取三次主机余量；实测不足不催用户。若达到候选条件可以提醒并按最新人类指示处理，须保留失败、独立准入，不自动重试。超过候选时间不再安排本窗口补跑，到绝对截止后只归档结果与同步，不继续计算。若明确终止，记录时间及原因后收尾。仅通知有意义的变化，不按轮次重复报告。

如另有授权尝试，仍须同一冻结作业/布局；新结果须服务 result validated、producer complete、模拟器退出 0，且 Windows sender-result validated/SSH 0，在有效期限内核两端 SHA、资源、walker 预算（原输入 6,573,679,297 字节、两端旧walker、原partial 15,867,904字节、cont1 head_tail的空partial、新两端副本及256MiB余量），再独立审计一次并全字段导出。当前没有任何可审核的新性能结果。新发布核索引/祖先、普通 push 后独立精确 ls-remote；不能因本地提交或非零状态缺证据而宣称已同步。
