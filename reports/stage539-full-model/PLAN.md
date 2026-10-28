# Stage539：完整模型地址工作集

用户于2026-10-28明确指出单矩阵不能代表真实模型的TLB工作集，并要求开始实验。本轮不使用Stage537/538的单矩阵结果外推完整模型。

## 已冻结的真实混合trace对照

使用已有SmolLM2-1.7B完整24层、169次GEMV/token的已验收trace：1个完整decode预热、1个完整decode测量。保留全部普通CPU指令、各矩阵独立地址、跨token的相同权重地址。新跑baseline、PIM L1 Oracle、PIM STLB Oracle三项。

继承Stage537通过Release/ASan的full_pages二进制；相对Stage536的matrix_base_vector改为完整操作数范围的逐页翻译，允许指令内同页复用与在途walk合并。保持有限计算黑盒、CPU合并、同一旧物理布局、同一ROI和MMU配置。不用Stage536结果作新基线。

新目录stage539-full-model-v1；CPU2/6最多两项并行。RSS合计<8GiB、进程地址空间12GiB、系统可用内存≥32GiB、磁盘≥115GiB、新文件<512MiB、进程swap=0。完整trace回放沿用此前12小时/项上限，而非小算子180秒；不下载模型、不复制大trace、不扫描或重新hash旧trace/GGUF、不改系统设置。旧PID不能作为当前进程证据。

## 大模型地址序列实验

按固定官方配置构造Qwen2.5-32B/72B、Llama3.1-405B全部层的Q/K/V/O、gate/up/down和输出投影。各权重矩阵独立地址、所有输出块和归约块都访问，同一矩阵跨token地址不变。行/列主序分别执行；完整权重访问历史保留，不把被选窗口映射成小工作集。

第一步运行功能性TLB序列回放，报告完整虚拟权重容量、页面数、逐层及逐token的TLB请求/未命中。它不模拟walker并发或PTE服务时间，不能输出PTW等待、IPC或Oracle加速比；这些必须由匹配的有时序模拟验证。模型算术、attention/KV及普通CPU流量不包含在该结构化权重序列内，和上面的真实混合trace明确区分。

全模型功能回放的精确序列、替换策略、输入身份与测试在运行前写入独立合同。当前32B/72B/405B配置来源见reports/scale-sampling-20261028/inputs.json；不称为实际加载这些权重完成了文本生成。

执行补记：功能回放用CPU8/10最多两项，真实trace仍用CPU2/6最多两项；全部进程纳入8GiB RSS总限额。两个完整token的功能序列设3小时/项上限，避免套用小矩阵180秒限时；物理资源界限不变。12项功能回放和独立测试均已完成，当前只余真实混合trace三项时序对照在运行/排队。
