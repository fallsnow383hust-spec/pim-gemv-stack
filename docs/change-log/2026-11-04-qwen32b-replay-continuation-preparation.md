# 2026-11-04：原截止后的32B基线接续准备

用户已明确允许原14项64GiB baseline的未完成部分接续到北京时间21:00（13:00Z）。现有服务、发送器仍保留17:32（09:32Z）硬截止；本次只在本地准备接续程序，没有修改现有运行程序，没有部署或启动新服务、发送器、模拟器，也没有重新采集、运行模型或数值参考。

修改前只有延期授权和手工接续约定。新增 `experiments/qwen32b-replay/continuation_contract.py`、`prepare_continuation.py`、`test_continuation.py`：原截止后现场收集原服务状态、实际/proc完整命令/start_ticks/PGID/SID/cgroup/CPU、Windows CIM CreationDate与StartTime独立ticks、接收端口、原case结果及失败和systemd日志。只允许明确的原deadline守卫或systemd运行时限证据；仅有“现在已过17:32”或网络EOF不足以准入。早于截止的故障、主机资源故障、旧任务残留、身份变化、已使用的接续目录/once都拒绝自动接续。

已validated且producer complete、模拟器退出0的项从剩余清单剔除，即使completed列表尚未写回也不重跑；先收回并独立验收新完成项。仅选原14项内未validated的完整冻结job对象，保留原partial和失败。新清单在准备、服务启动、控制器和发送器入口重复核对，截止固定为21:00，不重新计时。已成功项不再审核或模拟。

源代码来自本轮已运行脚本的 `source-sha256.json`，生成前逐个匹配SHA。控制器run_job的AST完全不变，发送器send/candidates除新端口和截止报错文字外AST一致；验收器两端独立核对SHA为233a12f9b460865460bedc55dffc343b2b0f4642f905ff30e89d76d0d16ba372，模拟器仍为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3。不重新build或运行已有门禁，继承已验收的门禁回执及原设置/输入/布局。新代码和生成脚本摘要见 `continuation-preparation-validation.json`。

接续将使用独立服务器根 `/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-cont1`、系统服务 `pim-qwen32b-replay-cont1-20261104.service`、本地 `reports/qwen32b-replay-continuation-20261104` 和本地回环端口17737。此处只是预定位置，当前未创建服务器目录或服务。准备动作不启动服务；需要sudo时只请求用户本人交互认证，实验不重复授权。新会话材料仅在准入后生成，不输出、不提交，不读取旧会话key或SSH私钥。

资源配置保持原样：system.slice、普通用户xfy、模拟器CPU6/输入CPU2、memory.high/max=max、swap.max/current及VmSwap=0、AS128GiB、整机可用内存/磁盘均至少32GiB；没有恢复8GiB RAM停机上限。队列、原trace预算及窗口不变；服务器不落完整trace。64GiB布局仍不能与旧32GiB结果算speedup；不新增Oracle或优化矩阵，观察覆盖缺口和旧小模型严格数值失败保留。

16:16仅只读探测原服务：仍为原InvocationID fb7afab869b94e8894f37414ec39e4c6，两个真实任务进程和17736监听端口都在；新准入器正确拒绝提前接续。22项离线检查通过，涵盖时间窗口、身份变化、残留、完成项剔除、deadline和非deadline区别、partial归属、源AST及资源属性。它们是控制脚本测试，不是新增真实32B重放或小门禁性能结果。准备阶段曾发现本地巡检回执使用不同的两个时间戳字段名，按实际字段分别核对后通过；原实验没有失败或重启。

后续顺序：17:32原服务退出后先保存完整现场并验收可能新完成的项；运行 `prepare_continuation.py` 完成最新现场准入并仅部署新小文件；核对准备回执后启动新的受保护系统服务和Hidden waiter。waiter核验新listener与实际服务后只启动一次发送器；生成的 `start-continuation.cmd` 只用于该新服务的管理员认证。任何新失败保留现场，不自动重试；到21:00只收尾。

准备过程中第8项entry-warm4完成并独立验收，当前8/14，layer-001-warm4正常运行。实际接续端到端尚未执行，届时必须核对真实截止/退出和新服务身份。GitHub此前两次网络失败不影响重放；本次源码、日志及回执按普通提交/推送和独立ls-remote核验同步，实际结果见本轮publication回执。

[本轮报告](../../reports/qwen32b-replay-20261104/REPORT.md) · [准入测试](../../reports/qwen32b-replay-20261104/continuation-preparation-validation.json) · [只读现场与提前拒绝](../../reports/qwen32b-replay-20261104/continuation-probe-before-deadline.json)

16:33同步尝试先独立读到远端ff600f2fb06cc745003d874687d17e8a0fd0b686并确认祖先关系，普通推送9509190d0712b8ddb75fd6fdb4d08b4f3f7262d2在35秒内未返回。16:35再次独立ls-remote未能连接GitHub 443，无法确认推送是否已被接收；按“本地已保存、GitHub未同步”处理，不重复推送或声称成功。失败与独立核验回执分别为publication-eighth-case-continuation.json、publication-eighth-case-independent-head.json。第7/8项结果和接续准备均本地保留；实验继续，连接恢复后按当前远端与HEAD补同步。

16:51连接恢复，独立ls-remote精确匹配本地HEAD 7d20016ea8b893417640ec5d6897602e7c2f80ac，并核实本任务内容9509190d及回执3bbadc57均为其祖先；此前第7/8项与接续准备的待同步状态已解除。共享分支上的其他任务提交保留，不改写、不重复暂存。此前超时/连接失败回执仍保留，不能倒称当时已验证成功；后续新增回执HEAD另需独立核验。
