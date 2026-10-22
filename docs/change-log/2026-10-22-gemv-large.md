# 2026-10-22 · 7B/14B 原生 GEMV-only 扩展

用户要求把后来增加的7B、14B纳入原GEMV-only实验，解释14B中断、插桩后decode占比，以及补充L1 TLB MPKI。工作在独立仓库 `standalone/xeon-llm-perf` / [xeon-llm-perf](https://github.com/fallsnow383hust-spec/xeon-llm-perf) 中完成；本项目只记录关联，不把原生PMU结果当成PIM模拟器结果。

代码和固定计划提交 `f747ea9` 已普通推送到 `codex/larger-model-perf-20261021`，同时补齐该仓库此前未推送的14B失败记录。使用原GEMV插桩二进制，复用已有7B/14B权重与输入A，不下载模型；12次原始/插桩预验收后计划48次正式PMU（两模型、8组、3次重复）。CPU2单线程，55prompt、8预热+8测量，全层BF16、F32 KV、context256。

延续用户已批准14B限额40GiB地址空间/28GiB磁盘保留/24GiB可用内存、256MiB项目、180秒/次、单进程零swap，私有用户scope限制swap并保持SSH连接；不改系统设置。原mmap加载，非4k/THP对照。本独立GEMV活动与旧96次一致保留并报告minor fault，重大缺页/swap则停止，不降低或补齐原Phase A的零缺页验收。

此前14B原THP配对出现4次minor而停止，独立4k正式矩阵在第12条出现1次major而停止，留下11条有效前缀，B未启动。缺页位置仍未确认，不能把磁盘清理或新的GEMV-only运行说成旧问题已修复。

新代码Linux28项检查通过，Windows26项通过、2项Linux专属跳过。7B三对开销gate已通过，整段decode中位增加0.952%；14B gate仍在运行。此为阶段检查点，正式结果与最终同步信息将在同日追加。

L1未命中路径代理将按同一组同一次 `(STLB_HIT + WALK_COMPLETED) / instructions * 1000` 复算，分项保留。它不是精确全部L1 TLB miss；GEMV时间包含转换、调度、访存、计算与输出，不能作为翻译可移除时间。旧96次原件不变，仅重新导出可复算指标。

## 同日完成

12次gate和48次正式PMU全部完成，全部计数器running100%、零major和进程swap；7B/14B正式每次minor分别9/15，按预先定义保留。实际RSS14.285/27.676GiB，GEMV中位860.068/1657.930ms/token，GEMV占插桩decode中位99.314%/99.114%。读L1路径代理0.394867/0.337642 MPKI，退休读写STLB-miss合计0.034370/0.011394；读walker活跃0.048933%/0.045066%，不等于CPU停顿比例。

正式进程累计1599.588秒，decode窗口486.917秒，其中GEMV482.914秒，不含gate。48份新逐算子JSON/CSV及96份旧原件复算通过；本地、Git归档、服务器的131个报告文件SHA256一致。模型规模增加没有使翻译指标单调上升，不能据此断言其硬件根因，也不能把99%算子时间当成地址翻译可消除时间。

[完成报告](../../reports/xeon-gemv-large-20261022/REPORT.md)和completion.json保存本项目摘要；完整报告、原件、公式和代码位于独立仓库提交dad790eb264307a45035d79d2a6af2ddd60eb0a6，分支codex/larger-model-perf-20261021。本地与服务器数据已同步；服务器旧部署源码另存stash，未丢弃其他改动，未重跑失败样本。收尾磁盘约32.904GiB空闲。

独立仓库最新GitHub同步失败：两次本机普通push和一次服务器普通push遭遇连接/低速超时。**本地已保存、GitHub未同步最新报告**；已确认远端准备提交为f747ea9，实验完成状态不受此网络失败影响。本项目日志随后正常commit/push；如果同样失败，最终回复明确列出待同步提交，禁止声称两边完成。
