# 2026-11-02 · 32B采集准备授权与兼容性gate

用户明确回复“确认”，批准前轮方案：本地模型准备136 GiB、服务器新持久文件64 GiB、服务器空闲保留32 GiB、采集AS128 GiB先做Pin gate；RSS＋RAM<8 GiB、MemAvailable≥32 GiB、swap0保持。范围止于兼容性gate、官方BF16模型准备、reference和首条32B采样输入，不含正式时序矩阵。总预算从2026-11-02T02:14:30.601063Z至2026-11-03T02:14:30.601063Z，下载/等待计入，转换6h/reference2h/capture6h上限不重置。

官方Qwen2.5-32B-Instruct固定版本5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；沿用llama.cpp基底930e2fa5995789efbf249a8bf61325bb626e417b。来源哈希见前轮official-metadata和本轮metadata-fetch.json，6项旧工具哈希沿用已核验记录，不扫描历史trace/GGUF。新代码/证据仅放experiments/qwen32b-capture与reports/qwen32b-capture-20261102；服务器独立qwen32b-capture-20261102-v1。旧Stage541/542保持结束，不启动旧控制器、收集器或模拟器。

改动前仅有离线方案；本轮开始可执行资源与转换/采集兼容性验证。Pin 4.4＋冻结v12 tracer在AS128 GiB下运行微型sleep与64 GiB PROT_NONE地址预留均成功，进程树采样RSS峰值约216 MiB、swap0。这只证明地址空间兼容，不证明61 GiB模型可驻留或数值正确。新128 MiB合成文件在cgroup high48/max64 MiB、swap0下，16,777,216个uint64和32768个跨页探测全通过，maxrss42192 KiB，OOM0；证明受限文件页回收机制，不是32B资源验收。

首次服务配置使用MemoryOOMGroup被systemd在执行前拒绝，已保存PIN_SERVICE_setup_failure.json；只改为支持的OOMPolicy=kill，核验服务未启动后执行gate。Windows资源辅助代码的HANDLE类型缺失导致本地预检报错，补齐ctypes参数类型后验证通过，尚未涉及模型数据。失败证据及更正保留。

02:32:30Z以Hidden方式启动单实例官方权重下载器；依次读取17分片，每片完成后与公开LFS SHA256校验，状态见download-state.json，身份见download-launch.json。本地CPU2单线程、8 MiB块、物理可用≥8 GiB和RSS≤1 GiB守卫，下载网络中断仅恢复本任务新partial，最多3次；不恢复模型执行或重复正式case。小型配置/分词器已核验；转换、在线边界过滤、小模型兼容和32B数值gate仍待完成。PyYAML6.0.3和tokenizers0.23.3安装在本任务source/python-deps，未改全局环境。

新模型实际结果尚无，不能报告32B采样可靠或性能收益。冻结选层1/11/32/53/64＋entry/head_tail、前1/4层连续预热、BF16/F32 KV/context256/55+1+1保持；7B预取校准失败和旧负收益保留。任务处于进行中，最终代码SHA/验收和普通Git发布回执随后追加。

03:12追加：分块转换原语对65,280种有限BF16编码与固定gguf量化器完全一致，独立小型GGUF与原writer逐字节一致；固定分词器指纹qwen2/vocab152064通过。首次gate因错误假设所有added token均special而拒绝，随后严格采用固定转换器的CONTROL/USER_DEFINED判断并使用新fixture，失败保留。新输入契约独立分词55+1+1，teacher为32/4108，恰与7B相同；不因相同而省略分词器验证。

隔离source/build已完成，新增源文件清单及前后SHA、三项二进制SHA保存。修改仅强制mmap/关闭全文件预取、ROI外final logits及采集输出筛选/全局区间清单；功能仿真内核、精度、实际地址/依赖保持。新增有序边界帧、全流计数/寄存器/页区间和相同执行双输出gate；传输有限队列16 MiB、帧SHA/序号、本地128 MiB块、8 GiB总额，服务器无完整trace落盘。新构建改变PC的可能性已明确，未来正式比较须共用新输入，不能拿旧布局baseline计算收益。

小模型新旧CPU/AMX参考的三行147,456个logits逐字节一致、误差0、argmax一致。第一次native gate因启动命令漏PIM_STAGE512_NATIVE_GEMV=1，在ROI前主动拒绝，marker为空；符号/反汇编及源代码定位确认，原参考不重跑。恢复原必要环境设置后在small-compat-v2继续采集检查，原30分钟截止按v1收集启动时间计算，不重置。完整与筛选流正在传输，尚未宣称通过。其全流离线筛选比较、全局页/依赖和逐tile唯一覆盖验收代码已实现，待实际结果。

权重首分片已与官方LFS SHA匹配；网络超时、短HTTP响应及低速连接有失败快照。仅本任务partial断点接续，完整SHA门槛不变；读取改为64 MiB精确Range、低速窗口重连，三次连续零进展才退出。Windows身份核验曾因JSON日期自动转型安全拒绝，随后用UTC ticks＋完整命令核验后仅替换下载助手。最新身份download-resume3-launch.json，24h截止未变。以上尚不构成32B模型加载/数值/采样验收。
