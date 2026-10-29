# Stage539：全模型权重地址工作集

- `export_microarch_metrics.py`：从既有12份小型原始计数复核24组逐token计数，明确每千条PIM的MPKI分母；输出12组第二token指标及Oracle/PTW等未测字段（null）。只作数据审计，不执行模拟。超大模型时序微架构评估尚未完成。
- `start_replays.py`：既有完整24层SmolLM2-1.7B真实混合trace的新full_pages baseline/L1/STLB三项；旧输入只读。
- `model_inventory.py`：依据固定模型配置生成32B/72B/405B各层全部七类权重投影和lm_head，独立地址、跨token稳定地址。
- `tlb_stream.cc`：全部PIM tile的串行功能TLB序列，4KiB指令内去重；64项4路L1/1536项6路STLB，LRU。保持TLB直到两次完整token访问结束，逐矩阵仅清统计计数。
- `test_stream.py`：与独立Python时间戳LRU/页面集合实现逐矩阵逐token对比，另验每个元素恰覆盖一次。
- `start_functional.py`：先编译/测试，再启动三个模型×两布局×两页大小，最大两项并行；把同时运行的真实trace回放也计入内存守卫。
- `guard.py`：继承Stage538进程身份、资源、超时、保留失败证据的守卫。

真实trace回放用CPU2/6；功能回放用CPU8/10，合计最多四个计算进程。全任务RSS<8GiB、系统MemAvailable≥32GiB、磁盘≥115GiB、零进程swap、新文件<512MiB。完整trace回放每项12小时；全模型功能序列每项3小时。这些长序列不使用此前小矩阵的180秒超时，物理资源边界未提高。

功能回放无需分配权重值、构建逐页PA表或保存大trace。其完整GEMV地址空间真实按模型几何增长，但没有时序、walker合并、缓存层次、attention/KV/CPU访问或数值推理，因此不能输出真实Xeon MPKI、独立PTW、周期损失或Oracle加速比。两种路径的数据不能互相拼接成完整大模型性能结果。

旧单矩阵试跑保留为方法校准，不是本轮全模型结果。

最终状态：12项功能序列和3项真实混合trace时序case全部通过，任务进程组无残留。读取报告/检查点了解结果，不重新启动控制器。本地复核最终导出时使用`validate_replays.py <导出目录> replay-validation-local.json`，保留服务器原始最终验收文件；二者的源文件系统可访问性说明不同，测量指标应完全相等。
