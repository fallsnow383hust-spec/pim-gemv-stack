# 32B Oracle监测：按需读取规则

规则版本：2026-11-08.1。此文件是旧合同的读取索引，不是新的实验授权。批次已经失败收尾、监测已经删除；本次只整理提示模板。

## 三层内容

| 内容 | 保存位置 | 读取方式 |
| --- | --- | --- |
| 固定约束与证据索引 | 本文件、原manifest及准备/启动日志 | 本上下文首次接管或规则版本变化时读；压缩后若规则未保留，行动前补读 |
| 最新状态与证据路径 | MONITOR_STATUS.json | 每次先读，保持单个当前快照，不追加历史段落 |
| 历史结果与失败原件 | RESULTS.json、REPORT.md、dated log、验收及publication回执 | 只读变化涉及的项；不用全文重建历史 |

HEARTBEAT_BRIEF.txt仅引用上述入口。仅缩短用户可见回复不能减少已读入模型的内容；也要限制工具返回。固定规则不能每轮整份重读后再在回复中缩写。

## 每轮读取与写回

1. 先读MONITOR_STATUS.json。状态为closed且monitor_deleted为true时结束本轮，不连接服务器、不创建监测。状态文件缺失/损坏/与证据冲突时，不依据旧PID恢复工作；定点读取对应回执确认。
2. 对以后另行授权的活动批次，先读当前控制器状态、失败标志和验收索引，只返回任务状态、当前case、正式验收数量、资源异常、故障/发布事件标识和证据路径。不能把输入传输量当完成比例。
3. 身份核验和资源检查仍完整执行。详细原始输出存本地小证据文件；传给模型的摘要列出已核字段、结论和异常。running与validated项间交接分别处理，validated无simulator不是失败。
4. 用正式accepted/independent-audit/acceptance/export及配对摘要作为验收依据。只处理新增项；已有audit不得重复执行。无变化只记checked_at，不重复提交、粘贴历史或通知。
5. 新验收、故障、同步或终态事件才读取相关证据并更新短快照和报告。每次通知只包含“发生什么变化、影响、下一步、证据链接”。停止/安全异常不能因减字而省略。
6. 运行器写CHECKPOINT.json，监测写独立MONITOR_STATUS.json，避免覆盖生产者字段。活动任务的快照必须从本轮证据生成，不能硬编码当前21/66；保留来源时间与路径。查询失败记unknown，不能写成退出或零残留。

建议预算：心跳约300中文字以内；状态摘要约30行以内；正常工具摘要约1000 token以内。预算是减少噪声的目标，出现矛盾或新故障时允许展开必要证据。

## 保留的操作边界

- 只覆盖本轮32B六种Oracle/66项，同64GiB冻结布局；旧基线13/14及已验收项不得重跑，不改变输入、窗口或Oracle定义。entry不重跑，缺基线head_tail-warm4排除。不操作独立五级页表任务。
- 禁止自动prepare/deploy/auth/start/dispatch/send、重新认证、重启或平行副本、重采模型/trace、提高资源线或重置截止。历史服务身份只定位，任何处置前都核现场完整命令、start_ticks/PGID/SID/cgroup/limits/CPU/memfd及Windows双ticks；自动审批拒绝后不得绕过。
- 原服务pim-qwen32b-oracle-20261107.service，Invocation e1bf1215bad84566bf6cbf8e6d3544f4，端口17741。原48小时截止UTC 2026-11-09T03:42:59.697194，单项2小时；失败停批，不自动重试。当前已失败关闭，未来重启须另行明确授权和方案。
- 原资源：system.slice/xfy，memory.high/max=max，swap.max/current及VmSwap均0，AS128GiB；整机MemAvailable及磁盘free至少32GiB；每项启动50GiB三次10秒准入，运行中不重套准入线。单路，输入/收回/审核CPU2、模拟CPU6，RSS只观察。
- 旧输入6573679297B及旧两端walker仅stat；新归档与两端临时raw/gzip加256MiB余量计入总保留预算<8GiB，块<128MiB、队列<16MiB。密钥不读、不输出、不提交；不扫描/hash旧模型或大trace。
- 完整producer、sim0、validated结果、独立查询/收回成功及两端SHA才可验收；数据转发ssh_exits=[1]是原Sender.close语义，不能单独判失败。只删除已验收本任务重复副本，保留本地gzip和旧证据。
- 结果仅各自同64GiB ROI配对，不相加收益、不混旧32GiB分母或外推全模型；全程计数与测量窗分报，walk周期和不等于净全局损失。原数值认证及observer缺口仍保留。
- 实质变化按AGENTS写dated log及索引。仅暂存本任务小文件；先核远端祖先，普通push后独立ls-remote精确确认才标同步。网络失败明确记未同步。终态需两端退出、证据和发布状态保存；不把删除监测当归档聊天。

## 按需证据入口（均相对本目录）

- 冻结定义：manifest.json；准备/启动日志：../../docs/change-log/2026-11-07-qwen32b-six-oracles-prepared.md、../../docs/change-log/2026-11-07-qwen32b-six-oracles-running.md。
- 最新正式计数：CHECKPOINT.json中的status/accepted/planned/failed/not_started；逐项结论：RESULTS.json与accepted/<case>/回执。
- 当前终态：../../docs/change-log/2026-11-08-qwen32b-oracle-transport-failure-close.md、failure-close-20261108/verification.json、monitor-deleted.json。
- 实验发布：publication-close.json；本次提示模板发布另存publication-monitor-context.json，不能与实验结果提交混淆。
- REPORT.md为历史展开报告；正常检查不整份读取。若需要具体旧阶段，先按标题/事件定位相关段落。

复用到新批次时，应先获得相应授权，换成该批次自己的规则、状态路径和调度对象；不得直接修改此已关闭批次的状态来“恢复”运行。
