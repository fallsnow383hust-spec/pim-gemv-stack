# 2026-10-22 · 7B/14B 原生 GEMV-only 扩展

用户要求把后来增加的7B、14B纳入原GEMV-only实验，解释14B中断、插桩后decode占比，以及补充L1 TLB MPKI。工作在独立仓库 `standalone/xeon-llm-perf` / [xeon-llm-perf](https://github.com/fallsnow383hust-spec/xeon-llm-perf) 中完成；本项目只记录关联，不把原生PMU结果当成PIM模拟器结果。

代码和固定计划提交 `f747ea9` 已普通推送到 `codex/larger-model-perf-20261021`，同时补齐该仓库此前未推送的14B失败记录。使用原GEMV插桩二进制，复用已有7B/14B权重与输入A，不下载模型；12次原始/插桩预验收后计划48次正式PMU（两模型、8组、3次重复）。CPU2单线程，55prompt、8预热+8测量，全层BF16、F32 KV、context256。

延续用户已批准14B限额40GiB地址空间/28GiB磁盘保留/24GiB可用内存、256MiB项目、180秒/次、单进程零swap，私有用户scope限制swap并保持SSH连接；不改系统设置。原mmap加载，非4k/THP对照。本独立GEMV活动与旧96次一致保留并报告minor fault，重大缺页/swap则停止，不降低或补齐原Phase A的零缺页验收。

此前14B原THP配对出现4次minor而停止，独立4k正式矩阵在第12条出现1次major而停止，留下11条有效前缀，B未启动。缺页位置仍未确认，不能把磁盘清理或新的GEMV-only运行说成旧问题已修复。

新代码Linux28项检查通过，Windows26项通过、2项Linux专属跳过。7B三对开销gate已通过，整段decode中位增加0.952%；14B gate仍在运行。此为阶段检查点，正式结果与最终同步信息将在同日追加。

L1未命中路径代理将按同一组同一次 `(STLB_HIT + WALK_COMPLETED) / instructions * 1000` 复算，分项保留。它不是精确全部L1 TLB miss；GEMV时间包含转换、调度、访存、计算与输出，不能作为翻译可移除时间。旧96次原件不变，仅重新导出可复算指标。
