# Stage541运行与交接

## 2026-11-01 21:34：全部收尾完成，监测已删除

最终结果、日志、发布回执及无残留证据已普通push，独立远端核验e039a8dc4c49fe01de07b5477ba30f2ffc5579d1。应用工具随后确认删除同一stage541-7b，automation.toml已不存在；没有关闭或归档聊天。[删除回执](milestones/final-monitor-deleted-20261101.json)；[发布核验](milestones/publication-final-confirmed-20261101.json)。

120正式＋2gate均已独立验收，1.7B校准全通过，7B两Oracle通过、两种预热的预取收益/中性失败保留；没有计算或收集残留，无需继续监测或恢复任何进程。下文所有“待同步”“待删除”及接续步骤均为历史记录，不授权重新启动实验。

## 2026-11-01 21:31：最终成果已同步，进入监测删除收尾

普通push和独立远端核验成功至20c367072b02bb68cf99407859122759675a01bf；120正式＋2gate、最终报告与历史日志均已同步。21:31服务器实际/proc无本任务进程，Windows无collector/collect_once。发布回执publication-final-20261101-2130.json与本轮退出证据同步并核验后，使用应用工具删除同一stage541-7b。不得恢复任何计算/收集，不关闭或归档聊天；两种7B预取校准失败保留。

## 2026-11-01 21:03：实验与最终验收完成，仅余发布收尾

120正式＋2gate全部完成并独立验收，最终报告为[FINAL_REPORT.md](FINAL_REPORT.md)，[全量审计](milestones/final-audit-20261101.json)及[本轮日志](../../docs/change-log/2026-11-01-stage541-final-calibration.md)已生成。1.7B全通过；7B前1/4层预取的收益/中性校准失败保留，其余条件通过，不为此重跑或改变定义。

控制器于20:49:01完成，collector于20:49:16回收结束并自行退出；21:00后实际/proc与Windows查询均无任务进程。CHECKPOINT的completed=true、formal_validated=120、locally_validated=122；controller_identity_matches=false是已正常退出的预期状态，禁止据此恢复collector或模拟器。瞬态服务已因--collect回收，LoadState=not-found/cgroup不存在；结束后的默认MemorySwapMax=infinity不是运行时改变限制。

当前只需完成普通GitHub同步、独立远端核验及记录发布/删除监测回执。不得launch_resume、prepare、build、启动任何旧/新controller、collect_once或collector_loop；不得重采、重跑、删历史证据、扫描/hash大trace/GGUF。原SSH和资源边界仍适用，但无需恢复任何计算。当前监测继续到最终文档和本轮日志同步，若网络失败则如实保存本地并在后续心跳重试，不能把未同步说成已完成。同步后核对无新残留并删除stage541-7b，不需要等待校准失败变为通过。

下文为历史操作说明，不能覆盖本节的最终状态。

21:11：同一stage541-7b已通过应用工具改为“Stage541最终结果同步收尾”，ACTIVE、同聊天、每30分钟，回执final-automation-publication-only-20261101.json。21:09最终内容3deb31a的push失败，远端明确仍2556ddf；本地已保存、GitHub未同步。不要删除监测或恢复计算；之后只完成普通同步、远端核验及监测删除，发布历史保留。

## 2026-11-01 14:34：监测迁移至接收窗口

同一`stage541-7b`已通过应用工具迁移至聊天`01a195cd-8993-7812-95f5-b3496c2814b6`，读回ACTIVE、每30分钟；原目标version4（`01a14d08-5ee9-7ee1-8f24-12a60f4b1d9f`）不再持有该监测。没有另建自动化，原提示词、服务器控制器及collector不变。迁移前旧轮次已结束；本窗口统一处理后续日志与Git。原HANDOFF中“监测仍在旧窗口”为14:16历史快照，当前以本节和实际应用配置为准。[接收说明](../handoff-20261101-stage541/RECEIVED.md)；[回执](../handoff-20261101-stage541/RECEIVED_AUTOMATION.json)。

## 2026-11-01接续中：以下为当前操作说明

用户要求继续原实验。新控制器`/dev/shm/pim-stage541-20261029-v1/resume_controller.py`于03:40:04Z启动，用户级服务`pim-stage541-resume-20261101.service`。当前身份指针为`controller-current.json`，启动身份为`resume-controller.launch.json`；本地回执`resume-launch-20261101.json`。不能使用旧controller.py.launch.json判断新控制器，也不能再次launch_resume/prepare/build。

应用已确认新的30分钟心跳`stage541-7b`为ACTIVE，回执`milestones/resume-automation-20261101.json`。旧stage541保持历史删除状态；不要同时再建第二个监测。

固定只补原计划48个从未运行case：7B五个代表层及head_tail×前1/4层预热×四配置；之前72正式和2gate不重跑。原失败state、日志保存在`recovery-20261101`；本地原state为`milestones/resume-prior-state-20261101.json`。运行定义、输入、模拟器与评估门槛冻结。

本地新助手身份文件`collector-launch-resume-20261101.json`；日志`collector-resume-20261101.stdout.log`/stderr。常驻助手每60秒收集、验证、归档；collect_once增加OS互斥锁，禁止与助手并发运行。核对实际Windows命令/StartTime后使用其检查点；若助手消失，确认没有同路径collector_loop/collect_once进程后可按后文Hidden方式以新日志名恢复，只恢复收集。禁止将断网误认为模拟器停止。

可独立运行`experiments/stage541-layer-sampling/live_resume_status.py`只读SSH现场：核验新controller完整命令/start_ticks/PGID/SID，子进程、affinity、state和日志推进。prepare期间并无模拟器，必须准确写“生成样本”。不要扫描/hash旧trace/GGUF；本轮新样本的传输SHA按既有合同验证。

独立用户服务只对本任务设置MemorySwapMax=0；读回cgroup的memory.swap.max/current确认均0。仍守RSS＋RAM<8GiB、系统可用≥32GiB、AS12GiB、RAM<512MiB、新单缓存<384MiB、本地样本<8GiB、CPU2/6、每case12h/准备6h，持久服务器新增0。累计控制器运行预算72h：旧尝试89896秒，接续最多169304秒；无进程停止期间排除，含归档等待的实际运行不得排除。不能重置为新的72h。触线证据见recovery-20261101/guard-failure.json和failure.json。

已完成case由常驻助手独立验收，七单元齐全才给7B加权误差；原始计数先加权再求比率，不改选样或门槛追求正收益。记录有意义完成与故障，只暂存本任务小文件；大新样本不进Git。普通commit/push并核验，网络失败如实保留。

本次恢复的自动监测持续到原120正式＋2gate全部验收、最终校准报告与GitHub同步及无残留核验。Stage542已完成，不再启动或重新收集科学队列。普通接续无需再问用户。故障先保存现场、定位原因；可修复不改实验定义的宿主调度/收集问题后仅接续未运行项，禁止盲目重跑有结果/失败目录的case。不要因一次可恢复中断直接结束整个目标；确有原授权范围内无法安全推进的原因时明确报告。

下文为旧控制器历史说明，其旧PID、旧助手、停止/删除监测状态不能覆盖以上接续信息。

## 2026-10-31终止状态

发布已核验到417d3f；应用工具已确认删除联合自动监测stage541，回执为milestones/closeout-publication-20261031.json。该删除只结束过期队列的轮询，不代表7B剩余48项完成。

当前队列已于2026-10-30T10:11:34Z（北京时间18:11:34）在等待qwen7b-entry本地归档时触发任务进程swap保护，控制器和148个回放子进程均已现场核验退出。已完成72/120正式＋2gate，1.7B60项、7B完整4项及入口8项，剩48项未运行。10月31日只执行一次collect_once并独立验收，补回新入口采样265,467,438B及SHA收据，没有重启任何实验；旧Windows收集助手已退出，不应为这个终止队列重新启用常驻收集。

资源异常发生在归档等待期间，已完成回放资源记录通过；失败瞬间的swap字节与具体PID未保存。详情见REPORT.md及milestones/audit-20261031.json。原controller会从头开始，不是恢复入口。后续接续必须识别并跳过72项已验收case、保持原输入/布局/预热与失败证据，仅处理48项未运行任务；本次未实施或授权扩大范围。Stage542已完成176正式＋4gate，联合监测在本轮文档/日志同步及结束回执后删除。下面启动说明留作历史，不能据旧PID或旧ACTIVE标记恢复任务。

自动队列已启动，禁止再次运行prepare.py、build_remote.py、controller.py或旧阶段控制器。本轮固定120正式case＋2等价gate，具体见POLICY.json、PLAN.md和REPORT.md。32B/72B/405B仅定义选层策略。

## 已启动组件

- 服务器：`/dev/shm/pim-stage541-20261029-v1/controller.py`；初始身份见controller-launch.json及evidence/controller.py.launch.json。启动时间2026-10-29T09:13:18Z。历史PID仅用于定位，必须核验/proc启动ticks、PGID/SID和完整命令。
- 本地：`C:/pim_gemv/experiments/stage541-layer-sampling/collector_loop.py`；最新身份见collector-launch-v2.json，旧collector-launch.json仅是历史。助手每60秒取回小文件并核验来源SHA，自动下载新RAM样本到traces后发送SHA确认。它从不启动模拟器。
- 应用：本聊天heartbeat `stage541`，每30分钟，ACTIVE。只在有意义的完成、故障或需处理状态变化时报告。

## 读取与接续

先读CHECKPOINT.json的时间、formal_validated、state.current、controller_identity_matches和resources。每次另从服务器只读核验state.json、active.json、resources-current.json及当前生产者日志尾部，确认扫描序号增长；检查真实进程而非仅看历史PID。SSH别名pim-server，身份路径C:/Users/feiya/.ssh/id_ed25519_codex_pim_server，不读取密钥。

本地助手存活时禁止并发运行collect_once.py；会争用本地临时输出。核验Windows Get-Process的StartTime UTC ticks及Get-CimInstance Win32_Process完整CommandLine，必须与最新launch一致。PowerShell ConvertFrom-Json可能把时间自动解析为日期对象，不可用格式化字符串直接与对象比较。

助手确实消失时，可恢复仅本地证据收集，不重启任何实验：先确认没有同路径collector_loop.py或collect_once.py；使用bundled Python `C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe -X utf8 -B C:/pim_gemv/experiments/stage541-layer-sampling/collector_loop.py`，Start-Process必须WindowStyle Hidden，stdout/stderr用新的独立文件名，保存新launch身份，保留旧记录。断网失败等待后普通重试；不能据此把已完成case重跑。

若正在归档样本，服务器保持RAM副本直至本地bytes与SHA确认；下载仅限本轮新生成样本。traces/不进入Git。禁止复制/hash历史大trace/GGUF。

## 验收与已知汇总修复

本地summarize.py从原始output/producer重算指标，检查小文件SHA、ROI、计数、layout及资源。完整配对按semantic_input_identity_sha256判断；normalized_plain_sha256含输出路径，逐case不同是预期，原错误保留于collector-errors.jsonl。语义身份是冻结转换器、源stat、header/VM/ROI/计数构成的合同，不是独立指令体hash。不要修改服务器转换器来追平SHA，也不要删旧结果。

同模型、同单元、同预热的baseline才能计算收益。7单元齐全后才加权周期和计数，再求MPKI/平均walk延迟/加速比。完整参考齐全后检查POLICY.json预先声明目标；不改阈值、删负收益或增窗追求通过。Stage539只能用于同条件回归检查，不能拿其他模型baseline代算。

## 硬边界和结束

单模拟器CPU6，输入CPU2；进程RSS加RAM目录<8GiB，AS12GiB，MemAvailable≥32GiB，swap=0；RAM目录<512MiB，单缓存<384MiB，本地trace新增<8GiB。新服务器持久文件为0；未下调旧磁盘预留线。每正式case12小时、准备6小时、全队列72小时；不可自动放宽。冻结硬件full_pages、2组、96周期、128B返回及既有共享流量抽象。

控制器死亡、资源触线、验收失败先保存state/日志/实际身份与残留；不得盲目重启或重跑正式case。只修复不改变定义的本地收集/导出问题。终止失败且无安全自动动作时保存原因并暂停监测。

120正式case和2gate全部独立验收、前1/4层误差与收益排序报告完成、本地与GitHub同步并核验无本任务残留后，Stage541队列才结束。2026-10-30用户已授权并启动Stage542科学并行校准，同一个自动监测stage541现覆盖两队列；须继续按reports/stage542-science-sampling/MONITOR.md监测科学队列，等双方分别完成或安全终止、验收和同步后再删除此自动监测，不能因LLM一侧完成而提前停止。只暂存本轮文件，普通commit/push，失败如实登记。不要恢复已结束的Stage536/539监测。
