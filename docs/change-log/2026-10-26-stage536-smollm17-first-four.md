# 2026-10-26 · Stage536 1.7B首批四项完成并独立复算

## 目标和范围

按用户已批准的三个模型全层BF16、1＋1窗口、每模型baseline加六种Oracle、夜间自动接续计划推进。本次是SmolLM2-1.7B-Instruct的baseline、PIM L1/STLB/PWC四项完成；不是整个21项实验结束，也不是8＋8或稳态测量。没有扩大模型、窗口、资源额度或硬件参数。

21:23:39现场核对两个控制器的/proc启动时刻、完整命令及PGID/SID。1.7B控制器存活，四项已通过，三项PTE对照已于21:19自动入场；Qwen接续控制器仍为waiting_for_prerequisite。没有依据旧PID重启、重复prepare/run或另建控制器。资源为磁盘空闲126.101GiB、系统MemAvailable39.699GiB、Stage518+累计39.513GiB；1.7B目录约3.717GiB、树RSS约2.560GiB、进程swap为0，适用的4/12/115/55GiB限制均通过。合计Stage536新增文件约3.717GiB，小于48GiB。

## 数据、版本与方法

21:27:24采集结果检查点。只下载35个小文件共1,490,731字节，保存到`reports/stage536-multimodel/evidence-smollm17-20261026-2123/`。包括完成case原始replay计数、结果、验收、配置、资源文件，以及capture/conversion合同、输入、布局身份、已有trace.sha256和冻结验收源码。服务器小文件SHA256与下载后字节哈希逐项相等；驱动源码与原冻结清单相等。没有读取、复制或重新hash大型GGUF/trace，没有删除历史文件。

- 模拟器仍为Stage534 Release，SHA256 `0561d792a3e6f8ccec3917dd0bb4e2a0ce8b6690d650a1611d0fd71bbe38f565`；本次沿用启动manifest的二进制身份，不重新扫描二进制。
- MMU配置SHA256 `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`。
- 布局内部SHA256 `29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`；布局文件SHA256 `76433b9f158e872e96e336d009c6db49101884add4329894d28d05a62478561e`，沿用已有身份文件而不复制大布局。
- 冻结守恒验收源码SHA256 `ef8e65f3abd5eea3833a8df70baf9767b3c3d947c48ab7006bd4ad90fb9b8acb`。
- 新增只读下载脚本`collect_completed.py`，SHA256 `3517bfbc6e073e7219485e9f776639f7d0ea19324a9776d60394e1aa0548bf5d`；本地复算脚本`verify_completed.py`，SHA256 `d5c1554ae75aaeb8b87946563b178c65c7cb8eacfb4eee6128c5dbc4387c280f`。它们不加载运行中的控制器、不修改服务器实验文件，拒绝覆盖已有证据/结果目录。

修改前只有运行中检查点和服务器派生结果。现在保留原始小文件、逐文件哈希清单、可重复执行的本地守恒/配置验收和原始计数复算。Windows本地四项复算全部通过；SSH下载端在Linux成功执行并核验35个文件。复用冻结验收函数检查完整退休、ROI边界、翻译/数据守恒、矩阵基址/向量请求、128B结果、计算/返回吞吐；额外核查预期Oracle配置差异、同模型布局、CPU请求与数据请求、全部输出列/层覆盖和workload输入。原始计数独立算出MPKI、PTW PKI、walk均值、合并等待、周期下降、speedup与IPC，再逐项对照服务器results.json。未新增正式case或重跑旧case。

## 首批结果与口径

四项完整输入均104,077,657条指令，测量退休均50,839,817，其中PIM为1,671,168。baseline测量周期158,468,411；L1为157,866,346，减少0.379927%、speedup 1.003814；STLB为157,880,441，减少0.371033%、speedup 1.003724；PWC为158,435,339，减少0.020870%、speedup 1.000209。同一退休指令数下IPC倍数与speedup相等，不用宿主回放耗时算性能提升。

基线PIM L1自然tag miss MPKI为2.611555，STLB为0.936589；独立walk 47,616，合并等待已有walk 40,171，合计walk路径请求87,787。全部翻译合并等待43,725与“仅walk路径合并”不同。独立walk均值81.694周期；累计walk延迟不能当关键路径损失。

保留自然tag与有效miss两列。L1 Oracle的自然tag MPKI为32.871243，但有效miss与walk均为0；该值是干预运行自身TLB状态下的实际探测结果，不是基线的反事实未命中数，不代表Oracle翻译更差。CPU普通请求未被直接强制命中，但共享状态/调度变化仍可影响其计数。结果包含完整CPU/PIM分项和PTE首事务归属计数。

## 边界、失败与后续

本轮新完成四项及本地验收未发现失败。历史网络失败记录仍保留；上次检查点已确认推送至`c89752e`。本次只暂存本任务日志、派生结果、报告与两个辅助脚本，普通commit/push至`codex/stage536-multimodel-20261026`；大证据继续本地和服务器保存，公开JSON包含其SHA256。

当前结论只适用于此1.7B、此1＋1输入及Stage534参数。模型全层BF16/F32 KV/context256，两个PIM组96周期计算/II96、128B返回与CPU合并不变；PIM取数理想供给、未计PIM数据与PTE的DRAM争用。原生产者和形状覆盖通过不等于独立完整logit认证。不能把Stage535或其他模型baseline混入，也不与真机perf页策略收益混算。

三项PTE对照继续运行，随后服务器控制器自动放行7B/14B；等待七项通过的状态不能写成Qwen已开始计算。21项结束后再做最终汇总。报告见[首批结果](../../reports/stage536-multimodel/SMOLLM17_PARTIAL_20261026_2123.md)，完整派生计数与小文件哈希见[JSON](../../reports/stage536-multimodel/SMOLLM17_PARTIAL_20261026_2123.json)。

## 推送记录

首批结果本地提交为`e03e87f`。首轮普通push遭遇`Recv failure: Connection was reset`，本地已保存，本次新增记录尚未确认GitHub同步；上次确认远端为`c89752e`。保留此次失败后继续普通重试，不force push。实验控制器及本地验收结果不受推送失败影响。

记录首轮失败的本地提交为`af6c6c5`。第二次普通push连接github.com:443约21秒后失败，错误为`Could not connect to server`。本轮不继续密集重试；保留两次失败证据和待同步检查点，由后续夜间巡检普通重试。**本地已保存；GitHub本次新增结果尚未获同步成功确认。**
