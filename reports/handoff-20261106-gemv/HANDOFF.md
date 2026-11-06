# GEMV / PIM 两条实验路线交接（2026-11-06）

记录时间：2026-11-06T15:24:30.140598+08:00。本聊天为 version5，ID `01a195cd-8993-7812-95f5-b3496c2814b6`，本地仓库 `C:/pim_gemv`，分支 `codex/pim-vecmat-20261028`。用户要求整理本聊天和此前称作侧边的1.7B/7B实验，并移植到新聊天。已有完整报告只列[GitHub路径](GITHUB_PATHS.md)，不再复制全部历史对话。线程列表中未能唯一定位该侧边最新聊天，所以侧边结论以共享仓库的正式报告、检查点和失败证据为准，不把旧Stage5聊天当作当前侧边进度。

## 最新状态

|范围|已验收|当前运行|待办|
|---|---|---|---|
|本聊天32B / 64GiB固定基线|13/14|0|只缺head_tail-warm4|
|侧边1.7B/7B完整模型54项补测|21/54（旧3+新18）|0|33项未验收；不是全部未启动，要按逐项receipt区分|
|侧边完整第5层并行度诊断|14/14正式完整层、8/8短窗|已完成|仅解释已有数据|
|侧边仅增加walker|2/2完整层、3/3短窗|已完成|只有walker4→16，周期精确不变|
|侧边TLB相联度/组冲突|8/8完整层、5/5短窗|已完成|保留负收益，不外推完整模型|

实时服务状态见 SERVER_SNAPSHOT.json：32B旧单元、新retry单元及侧边24GiB单元全部not-found/inactive/MainPID0，未匹配到这些任务的进程。32B新服务器目录不存在，没有controller.once；侧边旧RAM根也已不存在。snapshot为观察时刻，不是未来状态保证。

## 本聊天32B

目标是为GEMV/PIM性能和翻译开销分析提供真实指令/地址时序输入及基线。抽象PIM数值输出正确性不是时序实验准入条件；保留以前严格数值失败，不宣称数值认证通过。

官方Qwen2.5-32B-Instruct、revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`、BF16。完整模型65,535,969,216B两端SHA及771实际张量核验完成；CPU参考曾通过，正式trace也已完整验收。新trace28块、3,716,156,622B，132控制帧、898 GEMV等记录验收见GitHub路径表。不要再采集、运行模型或重做CPU参考，也不要扫描/hash旧GGUF/trace。

硬件模拟容量由用户批准为64GiB，布局与旧32GiB不混算speedup。固定7单元（entry、层1/11/32/53/64、head_tail）×前1/4层连续预热，共14个baseline；目前7个warm1和除head_tail外6个warm4验收完成。13项统计、walker独立验收、全字段导出都已保存，不能重跑求收益。

11月4日旧窗口的head_tail-warm4遇21:00截止；11月5日新尝试运行127秒，整机MemAvailable30.99GiB触发32GiB保留线而被控制器终止，swap0，没有正式输出。8GiB任务RAM配额早已取消。启动检查当时未预留任务后续增长，现按13项最大RSS15.80GiB+32GiB运行保留+2GiB波动量，取整50GiB作为启动余量。旧失败及once保留在 reports/qwen32b-replay-final-20261105/。

11月6日用户明确“继续跑”，授权这次已诊断故障后的单次新尝试。新源程序 `experiments/qwen32b-replay/prepare_retry_20261106.py`，控制文档在 `reports/qwen32b-replay-retry-20261106/`。已离线验证重放/发送主体不变、原7200秒/32GiB守卫不变、三次50GiB准入及边界拒绝。两端旧任务退出和三份失败文件SHA独立匹配。15:16附近一次--prepare只读预检时约49.96、49.99、50.01GiB，前三次没有全部达标，在创建session/服务器目录前拒绝，未部署或启动。这不是新的正式实验失败。更早三次约45–46GiB。具体读数以readiness-1793949385.json为准。

新服务 `pim-qwen32b-retry-20261106.service`，根 `/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-retry-20261106-v1`，端口17740。准备成功后文件在本地报告session子目录。新7200秒从本人sudo认证后受保护系统服务实际启动起计，传输和验收计入，失败不重置。现在尚未开始计时。

范围与资源完整合同见当前MONITOR.md：system.slice/xfy；输入CPU2、模拟器CPU6；memory.high/max=max；swap.max/current0、VmSwap0；AS128GiB；整机运行可用>=32GiB、磁盘>=32GiB；队列<16MiB；保留trace累计<8GiB、块<=128MiB；无服务器整trace。旧partial15,867,904B和所有两端walker都要计预算。不得降低守卫、调整其他任务或重新开放模型/窗口/Oracle/优化矩阵。

## 侧边1.7B / 7B

最新完整模型批次是 reports/llm-full-matrix-20261104/resume-20261105/，原布局4KiB/full_pages、全模型1个decode预热+1个decode测量。其24GiB为该侧边批次的宿主预算，不能套用到32B。21/54是保存的独立验收计数；report含两模型的PWC、PTE路径Oracle、MSHR/walker/端口等已完成对照。

raw/failure.json显示控制器在打印ACCEPTED/FAILED时发生BrokenPipeError，结束日志returncode255；这轮4192条归档资源样本的resource_violations为空。另有8个case级failure，它们可能发生在已有输出之后；不能把所有标失败的case简单等同于没有验收结果，也不能为修日志盲目重跑。先按独立验收集、实际exit、producer和result逐项合并。剩余33项需要先区分已启动失败与未启动，修复标准输出断管导致控制流程退出的问题；本次迁移没有授权重启侧边矩阵。

以前整层结论与全模型必须分开：完整第5层联合增加MSHR与walker省约5.086%/7.492%周期；额外PTE槽增至约5.305%/8.127%。单独walker4→16无收益，因为两级MSHR各4限制进入请求。两模型完整层容量/冲突结果、大页、预取、驱逐复用另列GitHub路径，不能把单层结论自动扩大为完整模型。

## 接管和同步

仍有唯一自动跟进 `32b`，每10分钟，当前归属本旧聊天；此前用户明确“恢复本轮自动跟进，完成后删除”。用户要迁移不等于关闭/归档聊天。新聊天先检查已有自动任务目标与当前session/once/实际进程，更新这一个monitor到接管聊天后再独占推进，不能新增第二个监测/发送/服务。交接文件为快照，旧monitor可能在后续醒来更新状态，所以每次读最新CHECKPOINT和现场。

普通接续不再问实验授权。满足三次50GiB/磁盘32GiB后一次--prepare，核部署回执；sudo确需本人时只打开一个新认证终端并请本人输入。不能凭“已输入”重复启动，必须核实际Invocation和进程身份。尚无认证入口，不要执行11月5日旧cmd。每次失败先保存真实证据，仅处置身份完整核实的本任务进程。

Git远端原精确同步为3f7f6f89；侧边最终21/54结果已经在本地祖先567a1267提交，原推送失败。迁移提交会在检查祖先后普通push，成功则连同该已提交祖先同步；最终以本目录publication.json的独立ls-remote为准，不把旧失败回执覆盖成当时成功。工作区仍有大量其他改动，仅本任务明确小文件与新日志可暂存；CHANGELOG另外8行属于其他PPT任务，应留在工作区。禁止force和合并默认分支。

## 验收边界与归档

新case需服务result validated、producer complete、sim退出0及本地sender-result validated/SSH0，核两端SHA和walker累计预算，在7200秒期限内一次audit_completed.py及collect_metrics.py完整导出。输入完整、性能、旧数值失败分报。请求或entry等待周期之和不能直接解释为净全局周期损失。32B全CPU清单没有独立全流对照；observer缺独立output-group、按角色驱逐页再访和全部资源占用者因果边。

归档只含小型交接、代码、报告与检查点；来源清单和逐文件SHA见ARCHIVE_MANIFEST.json，ZIP及关键文档摘要见SHA256SUMS.txt；ARCHIVE_VERIFICATION.json记录逐成员核验。没有密钥、会话材料、模型、大trace/walker或完整聊天原始记录。旧详细证据用路径引用，不重扫大输入。新窗口直接粘贴 NEW_CHAT_PROMPT.txt。
