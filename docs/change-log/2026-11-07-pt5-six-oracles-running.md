# 2026-11-07：五级页表六种Oracle认证完成，等待32B退出

用户选定CROSS的MSHR参数，并本人完成sudo认证。新服务已启动，2026-11-07北京时间14:10:38.997187创建固定72小时窗口，绝对截止2026-11-10 14:10:38.997187；等待、回放、收回及验收全部计入，不重置。当前为waiting_for_32b_exit，正式case尚未启动，独立验收0/168。既有32B任务未被修改或停止。

运行范围、源码及数据来源继承[准备记录](2026-11-07-pt5-six-oracles-prepared.md)和[实验报告](../../reports/pt5-oracle-20261107/REPORT.md)：1.7B/7B固定代表层与head_tail，前1/4层预热，共24个窗口，各新baseline与六种Oracle；不做完整模型回放。真实五级页表、TLB MSHR8/16、数据缓存MSHR16/32/64；其他保留项见manifest。旧四级数据保持历史有效性，但不能作新五级收益分母。

源码与配置未因认证改变；五级binary SHA256为3aee8d58efa701f584063215990ada518fd637178dae36777fc06557b82c4d18，准备代码提交01443d72ec04f75f6f460ce4d5bf11ac6ef3b3e3。126项C++检查、新旧四级完整输出等价和七组五级合成门禁均已通过；这些是小样本验证，不是正式模型收益。

服务pim-pt5-oracle-20261107.service、InvocationID 3834a5c7d8e64fbe91e35177190feb7f；控制器PID4138526/start_ticks224264274/PGID=SID4138526/CPU9，完整命令与system.slice/xfy身份现场复核通过。服务memory.max=8GiB、swap.max/current=0，AS12GiB；准备目录位于/dev/shm/pim-pt5-oracle-20261107-v1，正式模拟CPU8、输入CPU9。启动复核时只有控制器、无runs目录，任务RSS约19.25MiB、任务RAM目录约27.87MiB，整机可用约46.31GiB、磁盘约53.45GiB。运行守卫保留32GiB；正式前必须先确认32B退出，再满足三次50GiB准入。

Windows收尾与收集进程已核完整命令、父PID及CIM/StartTime双时间戳，见windows-live-running.json。服务器同一Invocation、完整进程身份、资源、等待前置条件及收集心跳见identity-verification-running.json。进程号仅作本次证据定位，后续必须重新核身份，不能盲目恢复。收集器逐项独立验收、写ACK后才继续下一项；故障停止，不自动重跑。没有新增聊天定时监测。

准备提交的两次GitHub同步分别预检超时及443连接失败，原失败回执保留。目前准备阶段为“本地已保存、GitHub未同步”。启动阶段使用独立codex/pt5-oracle-20261107工作树普通commit/push，先核远端祖先，再独立ls-remote精确HEAD；最终状态以publication-running.json为准。不同阶段的失败不覆盖后续成功回执，也不循环单独提交发布回执。

待办：等待既有32B退出及资源准入，依固定168项队列计算；按相同五级布局baseline报告周期减少与加速比，保留负收益；最终核两端工作进程退出并保存结果、失败及同步状态。当前没有新正式性能结论。
