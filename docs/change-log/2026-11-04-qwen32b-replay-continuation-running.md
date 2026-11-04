# 2026-11-04：32B剩余五项接续已启动并独立核验

用户已经授权固定14项64GiB baseline的未完成部分接续至北京时间21:00。本次没有追加实验授权或重开认证窗口；现场发现用户认证后的系统服务在18:29:45启动，原唯一Hidden waiter自动核验后启动一个发送器，18:29:48开始layer-011-warm4。原9项validated结果保留，剩余清单仍只有第11/32/53/64层及head_tail的4层连续预热。

新服务为pim-qwen32b-replay-cont1-20261104.service，InvocationID为17f95743b37749929bada41e121e999e，根目录为/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-cont1。实际system.slice/普通用户xfy、控制器PID3457568/start_ticks199898894/CPU2、模拟器PID3457651/start_ticks199899189/CPU6与回执逐项交叉核验；PID只用于定位，今后仍须现场核对完整身份。Windows原waiter28420、唯一sender26312、SSH15668的完整命令、CreationDate ticks、StartTime ticks、父子关系与CPU2均独立核验。后续不得重复管理员脚本、服务、等待器、发送器或当前case。

模拟器初始launch.json在exec瞬间捕获了空cmdline，原文件和摘要不修改。现场核对同一PID/start_ticks/PGID/SID/CPU/cgroup的实际完整命令，并对/proc/PID/exe指向的小型memfd可执行文件独立验SHA，确认仍为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3。额外11份新部署小文件SHA全部与冻结manifest相同；新job对象与原未完成清单逐字一致、config与原设置相同。此处补足真实身份观察，没有修改运行代码、重启或重放已完成项，也没有扫描旧模型/trace。

18:33现场资源符合约定：memory.high/max=max、swap.max/current=0、两进程VmSwap=0、AS137438953472字节，主机可用50,810,884,096字节、磁盘可用55,339,978,752字节。最近任务RSS10,706,325,504字节仅作观察，不以8GiB停机。没有新failure或guard-failure。systemd记录RuntimeMaxUSec为2h30min18s，controller/send内绝对截止仍1793797200，即2026-11-04T13:00:00Z；没有重新计时或延长窗口。

18:36发送回执为7,000,000/40,471,856条输入，387.797秒；这是生产/传输数量，不是模拟器退休指令或已验收数量。总完成数仍9/14，当前case尚无validated/producer complete结果；不提前收回walker或执行审核。后续每项完整退出后按预算核新小证据与walker的两端SHA，执行一次原audit_completed.py并全字段导出。原截止partial walker15,867,904字节仍保留并计入累计预算，不重跑旧9项。

固定64GiB布局、输入、预热/测量范围与统计口径不变；不运行模型、参考、采集、旧门禁、Oracle或优化矩阵。64GiB不能与旧32GiB配对算speedup；旧严格数值失败和observer部分覆盖边界保留。最终21:00截止，不能保证剩余5项均可在余下窗口完成，到期只保存已完成及partial/退出证据。

[运行报告](../../reports/qwen32b-replay-continuation-20261104/REPORT.md) · [实际身份独立核验](../../reports/qwen32b-replay-continuation-20261104/identity-verification-1836.json) · [实际可执行文件与11小文件SHA](../../reports/qwen32b-replay-continuation-20261104/startup-sha-independent.json) · [启动小证据](../../reports/qwen32b-replay-continuation-20261104/startup-evidence/collection.json)

此前认证结束及网络失败记录已在18:15普通补推并独立核验d8cb37196ddb685dd3236ee49f55a7b806bee26c。本次启动核验与新日志的同步状态以publication回执和完整HEAD独立核对为准，密钥、大输入及其他任务CHANGELOG行不提交。
