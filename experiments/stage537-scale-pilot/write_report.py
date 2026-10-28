"""Render the report from independently verified tables, without running an experiment."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/stage537-scale-pilot'
N=json.loads((OUT/'native-verified.json').read_text())
S=json.loads((OUT/'sim-verified.json').read_text())
names={'qwen32-ffn':'Qwen32B FFN','qwen72-ffn':'Qwen72B FFN','llama405-ffn':'Llama405B FFN','dense32768':'稠密科学矩阵'}
layout={'column':'列主序','row':'行主序'}
pressure=[];times=[];sim=[]
for r in N['rows']:
    pressure.append('| '+names[r['shape']]+' | '+layout[r['layout']]+' | '+
        ' | '.join(f"{r[k]:.6f}" for k in ['4k_l1_path_proxy_mpki','thp_l1_path_proxy_mpki',
        '4k_retired_stlb_miss_mpki','thp_retired_stlb_miss_mpki','4k_ptw_pki','thp_ptw_pki'])+' |')
    times.append(f"| {names[r['shape']]} | {layout[r['layout']]} | {r['4k_ms_per_gemv']:.4f} | {r['thp_ms_per_gemv']:.4f} | {100*r['pilot_wall_reduction']:+.3f}% |")
for b in S['rows']:
    if b['oracle']!='baseline' or b['name'].startswith('toy'):continue
    prefix=b['name'].removesuffix('-baseline')
    l1=next(r for r in S['rows'] if r['name']==prefix+'-pim_l1')
    stlb=next(r for r in S['rows'] if r['name']==prefix+'-pim_stlb')
    sim.append(f"| {b['shape'][0]}×{b['shape'][1]} | {layout[b['layout']]} | {b['cycles']:,} | {l1['cycles']:,} | {l1['speedup']:.4f}× | {100*l1['cycle_reduction']:.3f}% | {100*stlb['cycle_reduction']:.3f}% |")

text='''# Stage537：大尺寸 GEMV 与完整页面翻译的首次试跑

2026-10-28。用户授权“开始尝试做吧”后，完成独立实现、48项真机算子试跑和38项参数化PIM回放。目标是验证：不下载整个几十B/几百B模型，能否保留真实矩阵尺寸及地址步长来研究翻译；并让行、列两种布局都遵守完整访问页面的原则。

**已证明算子级路线能运行，也观察到明显的布局/访问顺序差异。尚未证明一个局部窗口能代表整个大模型，未得到几十B/几百B完整推理的性能结论。**

## 1. 到底运行了什么

统一记号为 `y_new = y_old + xA`，A的第一维是输入/归约维M，第二维是输出维N。这里“行主序/列主序”都针对这个A，不混用W=Aᵀ的命名。

| 尺寸来源/用途 | A：M×N | 单矩阵BF16存储 | 真机范围 | PIM回放范围 |
|---|---:|---:|---|---|
| Qwen2.5-32B FFN投影形状 | 5120×27648 | 270 MiB | 全部输出 | 前128个输出，完整M |
| Qwen2.5-72B FFN投影形状 | 8192×29568 | 462 MiB | 全部输出 | 前128个输出，完整M |
| Llama3.1-405B FFN投影形状 | 16384×53248 | 1664 MiB | 全部输出 | 前128个输出，完整M |
| 稠密科学计算基础算子 | 32768×32768 | 2048 MiB | 全部输出 | 前128个输出，完整M |
| 功能/输入等价性小矩阵 | 256×256 | 128 KiB | 另有小尺寸真机gate | 全部输出、两块 |

模型名仅表示**取自其配置的矩阵形状**：没有加载这些模型的权重、执行全部层或生成文本。官方配置的固定版本及形状推导沿用[此前来源记录](../scale-sampling-20261028/inputs.json)。科学负载是稠密GEMV，未运行完整BEM、GMRES或其他求解器。

真机使用固定公式生成矩阵值，BF16权重、FP32向量和FP32运算。所有输出与独立double参考逐项相等；没有根据零值跳过工作。自定义AVX-512内核，无AMX、无oneDNN，也不是此前llama.cpp内核。列主序用4列点积，行主序按32输出块沿行广播累加。**两种布局配有不同内核/访问顺序；布局之间不是只更改存储标签的单变量比较。** 同一布局的4KiB/THP对照则使用相同二进制及内核。

## 2. 真机：48项完成，测量如何获得

四种形状×两种布局×两种局部页策略×三种测量组=48项。三组分别是纯wall、需求读walk组、退休读写STLB-miss组，因此32项perf、16项纯wall。另4项小尺寸PMU gate不计入48项。

每进程1次GEMV预热、2次GEMV测量；每条件每组只有一次运行。CPU2单线程、逐项串行。分配、初始化、页准备、预热和输出校验在ROI之外；用perf控制FIFO准确打开/关闭同一ROI。每项都是完整矩阵运算，未缩小归约维。没有锁频或独占整台服务器。

所有PMU组running=100%；ROI零minor/major fault；受控进程零swap。矩阵VMA前后核验：4k臂大页覆盖0，THP臂100%。THP使用局部HUGEPAGE+COLLAPSE，未改系统THP开关。峰值进程树RSS约2.022GiB，测量期间最低系统MemAvailable约34.627GiB。

| 形状来源 | A布局 | L1路径代理MPKI 4k | THP | 退休读写STLB-miss MPKI 4k | THP | 需求读PTW PKI 4k | THP |
|---|---|---:|---:|---:|---:|---:|---:|
'''+ '\n'.join(pressure)+'''

| 形状来源 | A布局 | 纯wall ms/GEMV 4k | THP | 本次耗时减少 |
|---|---|---:|---:|---:|
'''+ '\n'.join(times)+'''

这些只是首轮观测值；一次配对不能给出稳定收益或置信区间。特别是部分THP条件翻译事件显著下降，wall反而更长，全部负值保留。THP还可能改变物理布局、缓存行为；具体变慢原因尚未定位，不能把差值全部归因于TLB，更不能改样本直到得到正收益。

本轮行主序内核跨行读取时步长很大，观察到较高的翻译事件密度；列主序点积的输入维连续。但两个内核退休指令数和访存组织也不同，MPKI不能单独作为二者的性能排名，更不能据此断言所有行主序LLM内核都差。原始计数另保留了每次walk数和指令数。

## 3. PIM：完整页面实现与38项回放

在冻结Stage534源码的独立目录新增`pim_address_mode=full_pages`；旧expanded/base模式保留。32×32块和向量的全部字节范围按4KiB切分；同一指令内同页且同权限复用一次实际翻译。物理范围由真实计时响应恢复，非基址页缺页会阻止执行。跨指令使用真实TLB复用及在途walk合并。

行主序表达为32段连续行片段，列主序表达为32段列片段，均加上向量。范围合并表最多66个跨页碎片，随在途指令有界；尚未另建其内部电路时序。CPU普通内存路径不变。计算仍为2组、每组96周期计算延迟/间隔、128B结果/10周期返回通道的Stage534黑盒假设。PIM矩阵/向量数据供给仍抽象，没有新增与PTE共享的数据流量；布局归属/gather也仍是原有抽象，不能把结果称为完整DRAM/PIM硬件验证。

参数化源只保存尺寸、地址、步长和窗口页面清单，运行时生成指令，避免预存全部逐条trace。两种布局的256×256分别测baseline及6种Oracle：PIM L1/STLB/PWC、PTE L1D/L2/LLC，共14项。四种大形状各测baseline/L1/STLB，两个布局共24项，总计38项。

每项1次运算块预热+1次同块测量，**不是1+1个decode token**。大形状只取前128输出，完整遍历M；仅包含PIM及累加器清零，地址寄存器初始就绪，缺少真实CPU循环、attention、KV和全层历史。页清单也仅含本窗口访问的页面。这是确定性的地址几何试跑，不是随机或代表性采样。

**下表仅为该128输出窗口的模拟结果，不是完整GEMV、decode或模型的加速比：**

| A完整形状 | 布局 | baseline周期 | L1 Oracle周期 | L1 speedup | L1周期减少 | STLB周期减少 |
|---|---|---:|---:|---:|---:|---:|
'''+ '\n'.join(sim)+'''

这些差异表明窗口定义和访问顺序非常重要；它们不能直接乘以输出块数、层数或token数推算整体收益。后续块可能具有不同TLB/PWC/缓存状态。真机内核和PIM窗口的指令、输入精度及计算系统也不同，不直接比较两表的绝对MPKI或收益。

toy两种布局与相同事件的逐条trace分别对照，周期、退休指令、翻译请求、MMU及整个measurement对象完全相等。toy描述文件510/507B，逐条文件48591/47823B；这只证明该小例可避免重复存储，不是大模型的固定压缩率。大规模页清单/布局仍逐页保存，尚未解决完整几百B地址空间的元数据成本。

每模型/布局的Oracle复用自己的baseline布局manifest；独立验证仅Oracle声明字段和manifest输入/输出不同。不能与旧Stage524/535/536的base-only或其他布局baseline配对。报告中的L1/STLB自然tag miss、有效miss、独立walk、合并等待均由原始ROI分项重算，详见[38项表](sim-comparison.csv)。一条PIM能访问多页，因此按架构指令归一化的MPKI可以超过1000，不能直接与真机x86分母横比。

## 4. 从原始计数到表格

`native_pilot.py`保存perf原始CSV、ROI计时、矩阵smaps与guard资源证据；`parametric_pilot.py`保存原始summary、配置、描述符和物理布局。`verify_evidence.py`在本地重新核对1036个导出文件SHA256，并逐项重算：

- L1路径代理MPKI = `(DTLB_LOAD_MISSES.STLB_HIT + WALK_COMPLETED) / instructions × 1000`。它是可观察路径代理，不能称精确所有一级TLB miss。
- 退休读写STLB-miss MPKI = 同次退休组的`(miss_loads + miss_stores) / instructions × 1000`，没有把不同运行的中位数相加。
- 需求读PTW PKI = `WALK_COMPLETED / instructions × 1000`；WCPI = `WALK_ACTIVE / instructions`。walker活动不是CPU关键路径停顿，不能直接从CPI扣除。
- 纯wall每GEMV时间 = `ROI wall_us / 2 / 1000`；本次THP时间减少 = `1 - THP时间/4k时间`。
- PIM周期减少 = `1 - Oracle周期/baseline周期`；speedup = `baseline周期/Oracle周期`；IPC = `ROI退休指令/ROI周期`。每个配对退休指令相同，因此该配对IPC比等于speedup。
- PIM自然tag miss与有效miss分别相加矩阵/向量owner，分母为本窗口退休架构指令；独立walk与合并请求分开统计，平均walk时延为walk_cycles/completed_walks，未把合并请求重复当成独立walk。

审阅版原始计数和CSV文本在[evidence/native-counters.json](evidence/native-counters.json)、[evidence/sim-counters.json](evidence/sim-counters.json)；完整本地证据为`native-evidence-r2/`和`sim-evidence/`，完整服务器证据位于独立`stage537-scale-pilot-v1`。原始hash清单、源码和二进制身份见[provenance](evidence/provenance.json)。审阅版删去重复的大量事件归因数组，原始文件不改动。

## 5. 验收、失败和资源

Release与ASan/UBSan各5组CTest全部通过（含6项新增完整页面语义测试），参数化源加入后再次全部通过。覆盖行列范围、同页复用、tail跨页、实际响应PA传播、非基址页fault、非代表字节的store冲突和跨指令walk合并。参数化CLI功能等价性对照使用Release；不声称已对所有正式case跑ASan。

保留了以下失败，没有并入有效样本：ASan稀疏影子映射被12GiB虚拟地址上限拦截，改为仅ASan免该虚拟地址上限，RSS/系统可用内存守卫不变；参数化构建的JSON流提取重载歧义改为json::parse；首次CLI误传说明性JSON作为MMU参数文件，改用冻结stage510_decode_mmu.cfg并换新r2目录。另本地tar安全过滤在Windows路径检查时失败，改为校验路径/类型/体积后仅复制普通文件字节，再逐项核hash，无需重跑实验。证据见[gates-and-failures](evidence/gates-and-failures.json)。

元数据更正：本次原始配置继承的`assumptions.frontend`文字仍写着保留真实CPU循环/GPR生产者；这不符合本次参数化输入。实际行为以上述描述符、原始事件及报告范围为准。原始配置不改写，未来生成器已修正文案，未改变执行参数或重跑样本。

发布前另外从冻结父源码在Windows重建：首次4个文件仅因自动CRLF而哈希不同，归一化后内容一致。生成器改为显式LF后，新目录46个源码哈希与实际Linux构建完全相同；首次目录保留。见[source-reproduction](evidence/source-reproduction.json)。

本轮自限：新增文件<512MiB、进程树RSS<8GiB、系统MemAvailable≥32GiB、磁盘空闲≥115GiB、进程swap=0、每case180秒、构建900秒。普通进程地址空间12GiB，ASan例外如上。未下载完整模型、删除旧数据、调整系统参数或重启Stage536。结束快照为2026-10-28 18:32:12北京时间：本轮无存活进程，服务器新增约240.4MiB，磁盘余约119.5GiB，系统MemAvailable约36.8GiB；系统已有swap不等于本轮进程发生swap。

## 6. 接下来需要验证什么

下一步应先选一个可完整运行的小/中矩阵，对照完整执行与若干连续窗口：在开头/中间/末尾采窗，保留全局虚拟地址和相同全局物理布局，补足采样前状态，检查加权周期、walk数量的误差。不同形状、不同层和不同上下文应分层采样，再检查多个窗口长度/位置下结论是否稳定。若完整模型数据依赖、MoE路由或CPU流无法保留，就继续将结果限定为算子模型，不伪装成完整模型模拟。

真机需要预先固定重复次数、交替页策略并诊断此次负收益；模拟器需要逐渐加入真实CPU前端流、跨块/跨层历史以及紧凑页表/布局表达。通过这些校准后，才有依据把预算投入几十B/几百B范围的代表性测量。本轮到此完成首次试跑，没有自动扩展正式实验。
'''
(OUT/'REPORT.md').write_text(text,encoding='utf-8')
print('Report written from verified data')
