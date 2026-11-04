# 2026-11-04：32B 原定14项基线的逐项验收进展

用户要求完成真实32B指令/地址性能重放并尽量同次保存统计，已允许相同配置的剩余项接续至北京时间21:00。仍是固定7窗口×1/4层预热14个baseline；旧服务17:32硬截止未热改，不重采、不重跑已validated项，不启动Oracle或优化矩阵。

沿用官方Qwen2.5-32B-Instruct BF16 revision 5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd及已验收输入；配置、binary、MMU和64GiB全局布局不变。binary SHA为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，布局SHA为094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。来源/门禁/首项证据见[首项日志](2026-11-04-qwen32b-first-replay-accepted.md)。

| 完成项 | 测量指令 | 测量PIM | 测量周期 | 宿主耗时 | 验收 |
|---|---:|---:|---:|---:|---|
| layer-001-warm1 | 8,094,371 | 476,160 | 29,643,679 | 1370.47秒 | 独立通过 |
| entry-warm1 | 464,252 | 0 | 1,950,603 | 994.77秒 | 独立通过 |

14:32第二项entry-warm1完成，14:34现场确认旧模拟器退出，原控制器自动开始layer-011-warm1。Windows仍为同一发送器，其当前SSH子进程的完整命令、CreationDate/StartTime分别核对；服务InvocationID仍为fb7afab869b94e8894f37414ec39e4c6，system.slice与CPU2/6、memory.high/max=max、swap.max/current=0均符合冻结合同。没有新运行故障。

entry为实际CPU入口，0条PIM是正确工作量；PIM walk平均值为null，不解释成PIM加速或完美翻译。按SHA收回本项新小证据与51,840字节walker原始事件；独立审计通过405条CPU walker的ID/时序/直方图交叉核对、11组精确直方图、1行CPU分组计数及退休/范围/周期/请求守恒。完整summary字段、派生比率和覆盖说明已导出，未改正在运行的模拟器，未重复审核。

本项995个资源样本均符合约束，最大RSS约15.35GiB，最小整机可用约42.86GiB、最小磁盘约52.14GiB，swap=0。无固定任务RAM上限；采样检查不声称覆盖采样间隙。保留数据按旧回执及新walker双份、256MiB小门禁余量保守计6,904,617,409字节，低于8GiB；未扫描旧GGUF/trace。

当前独立验收2/14，第三项运行中；整组仍估计约6小时，21:00最终截止不变。此为两个正式ROI，不是16K小门禁，也不是整模型性能结论。各ROI及预热对照不能重复求和；新64GiB布局不与旧32GiB基线配对算加速比。观察覆盖缺口、未建模项及旧小模型严格数值失败保留，32B全CPU清单没有独立全流比较。

[本轮报告](../../reports/qwen32b-replay-20261104/REPORT.md) · [入口窗口独立核验](../../reports/qwen32b-replay-20261104/accepted/entry-warm1/independent-audit.json) · [资源核对](../../reports/qwen32b-replay-20261104/accepted/entry-warm1/resource-audit.json)。

14:38同步：远端恢复连接后先核祖先，再普通推送到codex/pim-vecmat-20261028；独立ls-remote精确匹配内容提交8b50df5ecbcc5cfbbff20b64863e0557e7726118。此前待同步的b0f07859/c64eb985已随本次祖先链补齐，旧失败回执保留。
