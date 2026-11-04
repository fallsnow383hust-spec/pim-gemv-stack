# 2026-11-04：32B 首个性能重放窗口独立验收

用户要求同一次重放尽量收齐统计，并已允许原14项剩余项目接续到北京时间21:00。唯一现有服务在14:16完成 layer-001-warm1 后自动进入 entry-warm1；未重采、未重跑已完成项。当前服务原17:32硬截止仍保留，到时只按已记录授权处理未完成项。

## 数据、版本与范围

复用固定 Qwen2.5-32B-Instruct BF16 revision 5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd 的已验收真实输入，仅64GiB模拟容量新基线。第1层前连续1层预热、包含跨token历史；测量8,094,371条架构指令，其中476,160条PIM。含预热/末尾前瞻发送27,121,568条，耗时1,370.47秒。此项为正式单ROI基线，非16K小门禁；不代表整模型或全部14项完成。

运行binary SHA256为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；output SHA256为cfa75016ce0b2345c039151db70537bfce57cde329d88d8037aec46b5451955f；全局15,652,692页布局SHA为094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。后续同基线项独立核对此布局，不能用旧32GiB或其他模型基线算加速比。

## 验收及统计

服务器result=validated、生产者complete、模拟器与Windows隧道均退出0；两端归一化输入SHA相同。11份新小证据按服务端SHA收回；31,199,488字节新walker事件按243,746×128字节和SHA验证，保留预算按旧回执及新增双份walker与256MiB小门禁余量保守计6,904,513,729字节，低于8GiB；不扫描/hash旧输入。

新增 experiments/qwen32b-replay/audit_completed.py 为只读离线核验，未改变正在执行的模拟器。独立检查完整范围、退休/请求响应/周期分解、PIM工作量、页数/布局/配置/binary/MMU身份；逐条验证独立walker ID、测量范围、时间单调、角色与22列观察计数，并将原始walker重建的4组精确直方图与在线观察器逐箱比较。5480行GEMV/reduction-round/角色统计、45组直方图、TLB驱逐再访/截尾守恒通过。全部14,815个原始summary字段和56个派生比率已导出，另有分组CSV、原始observer和覆盖说明，均来自这次重放。

本窗口29,643,679测量周期；互斥cycle_partition中的translation=1,557,589（5.2544%）。PIM独立walk242,741次，平均walker开始到MMU完成38.1672周期。独立walker全CPU+PIM cohort接收到walker平均1103.59周期、p99=4933；与38.1161周期的walker服务均值使用同一CPU+PIM cohort。两者是请求延迟，不得求和成全局净损失，也不能据此排除并行性或推断优化收益。

1369份运行期资源样本通过，最大任务RSS约14.62GiB、最小整机可用约38.59GiB、最小磁盘余量约52.14GiB，swap始终0；RSS只观察，无8GiB任务停机。首个模拟器现场已退出，原控制器与第2项新模拟器身份/CPU/cgroup核对通过，Windows仍为同一发送器及其新SSH子进程。

## 结论边界与后续

这是1/14已独立验收的结果，完整基线组仍预计约6小时；剩余13项继续原计划。observer-coverage.json明确记录部分覆盖：驱逐再访仅按level汇总全部角色，没有唯一被驱逐页及按角色再访分布；GEMV/round统计没有单独output-group聚合；post-eviction标志在首次后续demand清除；没有全部资源占用者因果边。此前准备清单中pending标签是历史状态，实际覆盖以该文件为准，不能称全部27类目标完全具备。无Oracle/优化配对，无数值认证；32B全CPU库存仍无独立全流比较，旧小模型数值失败保留。

[本轮报告](../../reports/qwen32b-replay-20261104/REPORT.md) · [独立核验](../../reports/qwen32b-replay-20261104/accepted/layer-001-warm1/independent-audit.json) · [实际覆盖及缺口](../../reports/qwen32b-replay-20261104/accepted/layer-001-warm1/observer-coverage.json)。

同步回执：首项验收内容提交1d23f19d1dc89bd22b2f6d1a32541fd973d6405a已普通推送并独立核对精确远端HEAD。随后字节检查发现Git文本换行规范化使1份源文件和8份小证据的仓库blob与原始文件SHA不同；本地原件和服务器收回SHA始终相同。已在本任务源码/报告目录加入局部.gitattributes禁用文本转换，逐文件核验暂存blob与原摘要一致，保留此修正记录；未修改运行二进制或重放配置。

14:31追加：源/证据字节保护提交b0f07859及其后续回执因GitHub HTTPS连续两次连接超时尚未同步；本地已保存、GitHub未同步该补充。首项验收内容1d23f19d此前已独立验证同步，两者不能混淆。实验第2项继续，网络恢复后先查最新远端祖先再普通推送，不重放或改服务。
