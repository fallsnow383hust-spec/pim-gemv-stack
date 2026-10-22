# 7B/14B GEMV-only 完成记录

2026-10-22，新完成12次原程序/插桩gate与48次正式PMU，旧四模型96次只重新计算指标，未重跑。
完整报告、原始计数与手算示例已保存于本地 `standalone/xeon-llm-perf/reports/gemv-large-2026-10-22` 和服务器。
[GitHub发布目标（待同步）](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/larger-model-perf-20261021/reports/gemv-large-2026-10-22/REPORT.md)：三次普通push因网络失败，当前不能声称新报告已在GitHub发布。

| 模型 | GEMV/token | GEMV ms/token | 占插桩decode时间 | 读L1路径代理MPKI | 退休读写STLB-miss MPKI | 读PTW PKI | 读walker活跃比例 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen2.5-7B | 197 | 860.068 | 99.314% | 0.394867 | 0.034370 | 0.025084 | 0.048933% |
| Qwen2.5-14B | 337 | 1657.930 | 99.114% | 0.337642 | 0.011394 | 0.010216 | 0.045066% |

同次全部权重GEMV时间/decode时间是“占插桩后decode时间”，先逐次相除再取中位数。算子时间包含转换、调度、计算、等待数据和输出，并非纯乘法器时间，更不是翻译开销。当前单线程、逐token、短上下文实现中，权重GEMV确实是主要耗时对象；不能推广到所有推理实现或把约99%解释成翻译可消除时间。

旧报告重点展示STLB-miss，遗漏了L1未命中但STLB命中的路径；原始事件已有，本次六模型统一补充。读L1路径代理=(STLB_HIT+WALK_COMPLETED)/同次GEMV指令数×1000。因为事件有合并、推测和完成口径差异，这不是精确的全部L1 miss数。读写L1分开保留，PTW与WCPI均不能当成CPU停顿。

实际最大RSS7B为14.285GiB，14B为27.676GiB，但翻译指标和walk/token没有随规模单调上升；本数据未隔离硬件根因，不作“更大必然更高翻译压力”的结论。

48个正式进程累计1599.588秒，decode测量窗口486.917秒，其中GEMV482.914秒；不含gate。模型加载、prefill、8token预热不计入ROI。全层BF16/F32 KV、CPU2单线程、context256、输入A、原mmap加载、原GEMV二进制及算术库保持；prefill AMX、decode AVX-512 BF16，无oneDNN。

正式7B每次9minor、14B每次15minor，均0major/进程swap、PMU running100%。这是预先允许并报告minor的独立GEMV活动，不是零缺页Phase A。旧14B大页配对因4minor停止、独立4k矩阵因1major停止的事实保留；缺页来源未定位，旧实验仍未完成。本次不计算14B大页或TLB Oracle收益。

用户批准的40GiB地址空间/28GiB磁盘保留/24GiB可用内存、256MiB项目、180秒/进程边界保持。所有采集顺序执行，私有MemorySwapMax=0作用域，未改全局VM、未下载新模型。Linux28项检查通过，Windows26项通过/2项跳过；48份新JSON/CSV及96份旧算子计数复算通过，提交归档131个报告文件SHA256一致。

独立仓库数据提交 `dad790e`，分支 `codex/larger-model-perf-20261021`；本目录completion.json保存汇总和原报告哈希。同步状态见[当天修改日志](../../docs/change-log/2026-10-22-gemv-large.md)。
