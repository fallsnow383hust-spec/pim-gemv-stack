# Stage537：完整页面与大 shape 小样本

这是2026-10-28用户“开始尝试做吧”授权下的独立试验入口。来源为冻结Stage534；不覆盖其源码/二进制，不恢复Stage536，不下载权重。当前分支采用`y_new=y_old+xA`，同时考察A[输入,输出]的行/列主序。

已完成48项真机、38项参数化PIM及2项逐条trace等价性对照；[结果与范围](../../reports/stage537-scale-pilot/REPORT.md)。`curate_report.py`汇总审阅版原始计数，`write_report.py`从独立复核表生成报告，二者均不运行实验。

## 实现

- `prepare_source.py`：核对`base-source.json`后，从冻结源生成独立构建目录。新增`pim_address_mode=full_pages`，旧expanded/base模式保留。
- `full_pages`：保留完整操作数范围，按4KiB区域做**单条PIM指令内**映射复用；代表请求仍走有限端口、TLB/STLB和walker。物理范围从实际计时响应恢复，不用理想翻译补齐遗漏页。跨指令沿用真实TLB复用及在途walk合并。
- 行主序在新模式按32段连续行片段表达；旧逐元素gather仍留在旧模式。PIM部分和/旧累加器依赖、计算组、计算与返回时序不变。
- `stage537_tests.inc`：6项语义测试，覆盖行列范围/同页复用、tail与跨页、真实响应PA传播、非基址页fault、完整物理范围排序、跨指令walk合并；在原有self-test中执行。
- `stage537_parametric.inc`：直接按尺寸、步长与四累加槽循环生成指令，不预存全部逐条trace。仍显式保存本窗口涉及的页表/布局；没有实现几百B完整地址空间的紧凑映射。

单指令4KiB复用表最多容纳本tile/向量的66个碎片对应关系，随在途指令有界。它并非免费、无限的跨指令翻译缓存；本版没有另给范围合并器添加逐周期内部电路时序。大页上的细分区域仍可能分别发起TLB查询，由TLB处理大页命中，本轮PIM试跑只用4KiB。

## 两种试跑范围

`native_shape.cpp`和`native_pilot.py`在Xeon上完整执行四张合成矩阵：Qwen32B FFN 5120×27648、Qwen72B FFN 8192×29568、Llama405B FFN 16384×53248、稠密32768×32768。权重BF16，**输入向量及运算为FP32**，自定义AVX512乘加/转换内核，无AMX/oneDNN，非此前llama.cpp内核。行/列内核分别沿输出广播和列点积组织；它们不是只改一个布局标签的相同指令序列。矩阵数值是固定公式生成的有限精确二进制数，所有输出与独立double参考逐项相等。

每个shape×布局×页策略：1次预热、2次测量GEMV；一项wall、一项load_walk组、一项retired_combined组，共48个试跑进程，另4个小尺寸PMU gate。每条件每组只有1次重复，不称正式稳定收益或完整模型推理；科学矩阵也不是完整BEM/GMRES求解器。`perf_window.h`复用既有原生项目的ROI控制头，准确来源哈希在native-build.json。

`parametric_pilot.py`的小矩阵256×256测完整运算、每布局baseline及6种Oracle，并与同样事件的逐条trace核对。四个大shape各取第一个128输出块，保留整个归约维，测baseline/L1/STLB；1次块预热＋1次块测量，与decode token无关。仅包含PIM及累加器清零，地址寄存器视为就绪，无完整CPU、KV或attention流；只导入窗口用到的页。这是页面几何试跑，**不是经过代表性验证的采样方法**，也不对全模型外推。

两个布局各自共享baseline/Oracle的同一物理布局manifest。2组计算资源、96周期计算延迟/间隔、128B/10周期返回等Stage534声明假设不变；数据供给仍为抽象服务。

## 资源与验收

`guard.py`对每次新子进程记录PID启动时刻/PGID/SID、命令、RSS、VmSwap、系统可用内存和磁盘，再判守卫；失败样本先保存，再仅停止本任务验证过的进程组。逐项串行、CPU2（构建允许CPU2/3，-j1）。边界：新目录<512MiB、任务进程树RSS<8GiB、MemAvailable≥32GiB、磁盘空闲≥115GiB、进程swap=0；普通任务地址空间12GiB、每case180秒，构建900秒。仅ASan测试因稀疏影子地址预留免RLIMIT_AS，实际内存等守卫不变。

页策略只对本次匿名矩阵施加NOHUGEPAGE或HUGEPAGE+COLLAPSE，smaps前后必须证实4k臂0大页、THP臂≥95%大页和零swap。分配/初始化/触页/预热/验证在ROI外，ROI必须零缺页。PMU group必须全部有计数且running=100%；缺失/无效不能写成0。WALK_ACTIVE是活动，L1路径是代理，THP效应不是理想TLB Oracle。

`export_evidence.py`只导出已完成的小文件证据；`verify_evidence.py`在本地核验tar哈希、逐文件SHA256、原始CSV、ROI/页覆盖和派生比率。全量证据在本地reports和服务器独立目录，公开报告只引用审核后的计数与受控证据。

## 复现与故障保存

入口均为Linux，运行前需现场核对资源和目标目录为空；不要对已完成/失败目录直接重复启动控制器。

1. 准备独立目录及固定父源码；`build_gate.py`构建Release/ASan并跑原有及新增测试。
2. 本次首次ASan启动被新守卫的虚拟地址上限挡住，`finish_gate.py`保留失败后仅修正该启动问题。
3. `native_pilot.py`完成真机试跑。
4. `upgrade_parametric.py`把参数化源加入独立试验；首次构建的JSON提取与ChampSim移位重载歧义由`finish_parametric_gate.py`保留证据后修复。
5. `parametric_pilot.py`首次将说明性JSON误作CLI的MMU参数文件，尚未进入测量；r2改用冻结`configs/stage510_decode_mmu.cfg`，使用新数据/运行目录，保留旧失败。

以上repair脚本用于解释这次试验历史，不是新环境必跑步骤。最新`prepare_source.py`已包含最终源码修复，最新`build_gate.py`已包含ASan启动处理，最新parametric_pilot默认使用正确MMU格式。未来完整模型代表性采样、跳过区间状态预热及页表紧凑表示尚未完成，不能宣称本次已解决全部规模问题。

测后元数据更正：历史配置继承的`assumptions.frontend`文字不适用本参数化输入，已在报告说明并修正未来生成器文案；原始配置和实验结果不改写。审阅版sim-counters.json同时保存原始配置与该更正。
