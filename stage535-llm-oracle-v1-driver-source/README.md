# Stage535 LLM 实验驱动

复用已验收的 Stage534 Release 二进制；不改写历史模拟器、模型或 trace。

- `campaign.py prepare/run ROOT`：现存完整28层1＋1短窗口的7组试跑；同一布局、最多两项并行，旧资源守卫不变。
- `check_driver.py FIXTURES`：在已有7组合成输出上验证统计，并拒绝35个损坏计数样本。它检查驱动，不替代真实负载验收。
- `budget.py`：只读历史小型元数据，估计重采空间，不重新hash大型旧输入。
- `full_campaign.py prepare/run`：使用用户于2026-10-25批准的40GiB新增预算、115GiB磁盘保留与55GiB累计上限；短窗口全部通过后，依次运行参考、Pin采集、gzip-6、原生指令转换、覆盖/完整性验收及7组同版回放。失败停止所属进程组，不自动重试。
- `convert_full.py`：复用保留的Stage513原生trace转换器，只将新输出设为已用过的gzip-6无损压缩；不进行GEMV替换或合成动态指令。

完整队列固定现有28层DeepSeek-R1-Distill-Qwen-1.5B BF16模型、F32 KV、context256、单线程、8＋8和原teacher输入前16项。只对PIM需求进行Oracle干预。原始及转换trace保留，不下载新模型、不删除历史文件。

模拟器完整退休、ROI、布局SHA、CPU/PIM翻译和数据请求、128B结果、计算和返回带宽约束均检查。速度收益来自模拟周期；主机wall仅用于估计队列耗时。输出质量的严格数值认证未由本驱动建立。

详细参数、公式、预算和解释边界见 `reports/stage535-llm-oracle/PLAN.md`。当前运行状态必须现场核验，不能根据旧PID恢复任务。
