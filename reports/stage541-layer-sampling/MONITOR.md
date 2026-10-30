# Stage541运行与交接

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
