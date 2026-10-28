# Stage538：采样校准、配对重复与步长诊断

用户于2026-10-28要求继续推进。本目录保存独立控制脚本；Stage537源、原始结果和模拟器二进制不覆盖。

- `native_repeat.py`：4种完整矩阵×2布局×2页策略；每组3对perf、5对纯wall，共176项。通过`prepare_native.py`仅在ROI外增加NUMA及瞬时频率观察，算术函数源码与Stage537相同。新二进制只与自己的页策略配对。
- `sim_calibrate.py`：2048×4096全矩阵参考，及三个固定窗口的局部/完整历史预热；42项共享一份全局物理布局。复用已验收的Stage537事件生成函数与二进制，完整trace与旧生成器逐记录相等。包含全部页，避免因局部重新分配PA造成对比不公平。
- `sim_recover.py`：本轮CPU4任务没有得到可观察CPU时间且SIGKILL待处理，迁移该任务线程至CPU6后退出；只补齐一个失败case及一个被中止case，保留40个有效结果。此脚本仅用于本轮历史恢复，不能在新任务盲目调用。
- `native_stride.py`：发现大页负收益后，冻结0/64B行间空隙、相同32768²逻辑矩阵、两页策略；3对各PMU组、5对wall，共56项，加L1/L2/L3退休load cache-miss组。新算术二进制两臂一致，不与前批binary混算。
- `sim_segments.py`：用8/16块分段、每段保留完整历史，36项合计完整覆盖矩阵；诊断测量边界，不把完整覆盖伪称采样。依然使用同一模拟器、同一PA布局和完整参考。
- `guard.py`、`sim_guard.py`：分别冻结native及sim调度版本。prlimit设置地址空间，避免在线程池使用preexec_fn；合计RSS/进程swap/系统余量守卫，记录PID启动时刻/PGID/SID。sim失败后停止队列；未确认退出的进程不能当作已经停止。
- `export_evidence.py`：导出完成的小证据，排除trace和二进制。`verify_evidence.py`独立核对归档/逐文件哈希、原始CSV、页覆盖、配对、布局、配置及比率。

所有正式计数ROI为1次预热、2次测量GEMV（native），或明确的whole/window定义（sim），不是decode token。原生均为合成值、自定义AVX-512、BF16矩阵/FP32向量运算；模拟为BF16输入地址与FP32结果的PIM黑盒，无完整LLM/求解器。两个布局指固定A[输入,输出]。

全局资源边界不提高：Stage538新目录512MiB，合计RSS8GiB，系统可用内存32GiB，磁盘115GiB，swap0，地址空间12GiB，每case180秒。native与模拟不重叠；新环境须先核验CPU可调度性，仅affinity允许列表/拓扑不能证明CPU正在获得运行时间。本轮后续仅使用CPU2/6；`sim_calibrate.py`保留最初三CPU版本以对应失败证据，重新部署前必须据现场核验选CPU，不得照抄CPU4。

证据、结论和下一步见[报告](../../reports/stage538-sampling-calibration/REPORT.md)。没有自动重跑旧Stage536，没有下载整模型权重，没有改变系统参数或其他进程。
