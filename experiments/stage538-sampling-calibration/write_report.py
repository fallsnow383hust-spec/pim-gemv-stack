"""Create the Stage538 report and bounded provenance from verified evidence."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/stage538-sampling-calibration'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
native=read(OUT/'native-verified.json');stride=read(OUT/'stride-verified.json');sim=read(OUT/'segments-verified.json')
names={'qwen32-ffn':'32B对应FFN','qwen72-ffn':'72B对应FFN','llama405-ffn':'405B对应FFN','dense32768':'32768²稠密矩阵'}
layouts={'column':'列主序','row':'行主序'}
nt=[];pt=[];st=[]
for r in native['rows']:
    nt.append(f"| {names[r['shape']]} | {layouts[r['layout']]} | {r['4k_ms_per_gemv']:.3f} | {r['thp_ms_per_gemv']:.3f} | {100*r['paired_reduction_median']:+.3f}% | {r['positive_pairs']}/5 |")
for r in stride['rows']:
    pt.append(f"| {r['padding_elements']*2} B | {r['4k_ms_per_gemv']:.3f} | {r['thp_ms_per_gemv']:.3f} | {100*r['paired_reduction_median']:+.3f}% | {r['4k_cache_l3_cache_miss_mpki']:.3f} / {r['thp_cache_l3_cache_miss_mpki']:.3f} | {r['4k_load_walk_read_ptw_pki']:.3f} / {r['thp_load_walk_read_ptw_pki']:.3f} |")
labels={'local':'单块重复预热，3位置加权','history':'完整历史，3位置单块加权','segments8':'完整历史，4段×8块','segments16':'完整历史，2段×16块'}
for r in sim['estimates']:
    if r['oracle']!='pim_l1':continue
    b=next(x for x in sim['estimates'] if x['layout']==r['layout'] and x['warmup']==r['warmup'] and x['oracle']=='baseline')
    st.append(f"| {layouts[r['layout']]} | {labels[r['warmup']]} | {100*b['cycles_relative_error']:+.4f}% | {100*r['reference_cycle_reduction']:.4f}% | {100*r['estimated_cycle_reduction']:.4f}% |")
text='''# Stage538：配对重复、步长诊断与采样边界校准

2026-10-28。承接用户“继续做”的要求，本轮完成**232项真机测量（176+56）、78项PIM模拟（42+36）**，另8项小尺寸PMU gate。所有有效样本已在本地独立复核；两项初始失败/中止保留，补齐后才进入有效集合。

本轮得到三个可直接支持后续方法选择的结果：大页负收益在部分内核上可重复；很小的行间padding能显著改变这种效果；约1%的总周期估计误差，足以淹没约0.03%的翻译Oracle收益。**现有单块加权法不能据此外推完整大模型收益。**

这里仍是合成GEMV与PIM地址/时序研究。真机借用32B/72B/405B的FFN形状，没有加载完整模型；PIM完整参考矩阵明确为2048×4096。不是全层decode，也没有执行完整科学求解器。

## 1. 真机重复：哪些大页效果可以复现

四种矩阵是5120×27648、8192×29568、16384×53248、32768×32768。统一A[输入,输出]；每种行/列布局各用匹配的自定义AVX-512内核，BF16矩阵、FP32输入和运算，所有数值结果与独立double参考相等。两布局改变了内核/访问顺序，不是只改一个布局标志。

每条件每PMU组3对、纯wall5对，两种页策略交替运行；固定1次GEMV预热、2次GEMV测量。共176进程（96 perf、80 wall）。相对Stage537只在ROI之外增加矩阵NUMA分布和瞬时频率观察，算术函数源码相同；新二进制独立配对，未把两轮时间混算。

| 形状来源 | A布局 | 4k ms/GEMV中位数 | THP中位数 | 5对耗时减少中位数 | 大页更快对数 |
|---|---|---:|---:|---:|---:|
'''+ '\n'.join(nt)+'''

配对收益先对同一repeat计算`1-THP/4k`，再取5对中位数；不是两个独立时间中位数相除。逐对值、最小/最大值、每组3次PMU比率都在[native-comparison.csv](native-comparison.csv)及[native-verified.json](native-verified.json)。5对不等于已获得普适置信结论。

所有受控矩阵前后都在NUMA N0，所有被测进程在CPU2；大页覆盖100%、4k臂0、ROI零缺页、进程swap0、PMU running100%。这些证据没有显示跨NUMA节点分配造成这批负收益。频率只是在窗口前后读取的瞬时值，不能当作窗口平均频率或完全排除频率影响。服务器未独占、未锁频；实验批次没有与本任务模拟器同时运行。

与Stage537相比，405B形状及32768²列主序的THP负收益幅度明显缩小，说明上一轮单次时间幅度不稳定；32768²行主序仍在5对中持续慢约3倍。相关翻译事件减少也被保留，不能只报告时间更快的条件。

## 2. 保持同样计算，给每行多留64B

针对上述现象，在新的独立诊断二进制中固定逻辑矩阵32768×32768、相同元素与运算量，仅把相邻行起点间距从65536B改为65600B。多出的空隙初始化但不参与乘加；实际矩阵从2GiB变为2GiB+2MiB，未扩大RSS/系统余量限额。

0/64B padding、两页策略、每PMU组3对/纯wall5对，共56项（36 perf、20 wall）；另4项小cache gate。增加本机perf支持的`MEM_LOAD_RETIRED.L1_MISS/L2_MISS/L3_MISS`，表示退休load指令的数据缓存未命中，**不是TLB miss**。分母仍是同组退休指令。

| 每行空隙 | 4k ms/GEMV | THP ms/GEMV | 配对耗时减少中位数 | 退休load LLC-miss MPKI：4k / THP | 需求读PTW PKI：4k / THP |
|---|---:|---:|---:|---:|---:|
'''+ '\n'.join(pt)+'''

两种padding都使用同一诊断二进制，均为N0、相同页覆盖与零缺页。无padding的5对大页全更慢；64B padding的5对大页全更快。THP绝对时间从约1748ms降到406ms，同时LLC未命中减少，而PTW PKI反而增加。

这直接证明本内核对行间步长非常敏感，缓存/物理访问行为能改变大页对照的方向；它支持进一步研究缓存、预取与地址映射的解释。**尚不能仅凭这些事件锁定某级缓存的具体索引冲突、内存bank冲突或其他唯一根因。** padding同时改变页偏移、物理访问序列等，不是纯TLB干预。详细L1/L2/L3 cache、TLB、walk及逐对时间见[stride-comparison.csv](stride-comparison.csv)。

## 3. PIM有了完整矩阵参考，才检验采样

本轮完整参考为2048×4096 BF16矩阵（16MiB），每128输出为一块，共32块。全矩阵运行一遍预热、再完整测一遍。8192条PIM指令加128条累加器清零，共8320条测量指令。行/列布局与baseline/L1/STLB共6个完整参考，共享一份完整全局PA布局（4097个数据页），地址、二进制及硬件参数固定。

其余实验分两层：

- 首批42项中的36个窗口：取第0、16、31块，比较“重复预热被测块”与“完整矩阵一遍+当前遍历前缀”的历史。三位置按预先划定的三段以11/11/10加权，属于确定性位置估计，不称无偏随机采样。
- 后加36项：把全部32块切成4段×8块、2段×16块；每段带完整前序访问历史。分段总共覆盖全部输出，**不是降低覆盖率的采样**，目的是测量边界本身引入多少偏差。

所有历史指令都真实回放，没有免费补热缓存。各运行在所选ROI起点排空前序请求；完整参考在整遍起点排空，分段/窗口在各自起点排空，位置不同。因此地址顺序得到保留，但不声称进入窗口时流水线及所有缓存时序状态完全等同于连续参考。端到端真实CPU流、attention、KV、跨层历史仍未加入。

PIM计算仍为原Stage534/537的2组、每组96周期计算延迟/间隔；8192条指令仅按计算资源给出的下界约为`8192×96/2=393216`周期。完整baseline为列主序393416周期、行主序393383周期，已很接近这个计算下界。

返回带宽仍受原有有限通路约束；PIM矩阵/向量数据供给保持抽象，未加入它们与PTE共享的取数争用。本轮没有通过这些实验验证完整DRAM控制器或真实PIM芯片。

完整矩阵L1 Oracle分别减少0.03355%、0.03152%周期。baseline独立walk却分别有4096、65536次，说明在**此矩阵、预热及理想数据供给假设下**，翻译活动大量与计算重叠。不能用walk数直接换算关键路径损失，也不能把此算子结论外推所有大模型。

## 4. 总周期误差小，不代表微小收益估得准

| 布局 | 估计/分段方式 | baseline总周期误差 | 完整矩阵L1收益 | 估计/分段L1收益 |
|---|---|---:|---:|---:|
'''+ '\n'.join(st)+'''

列主序“只预热自己”还把独立walk估为0，而完整参考为4096次。原因是单个窗口的映射可以留在TLB中，遍历整张矩阵时则有不同的先前访问。保留完整历史后这项walk数量误差得到修复，但周期收益仍受测量边界影响。

窗口变长后偏差缩小：16块分段的L1收益仍约为真实值的2倍，即使绝对百分点差已很小。完整覆盖也出现偏差，进一步说明不能只把问题归因于选错了三个位置。这里没有事后扣掉某个常数，也没有选一个“看起来接近”的窗口冒充通过。

因此，研究约0.03%量级的收益时，以“总周期误差低于5%”作为采样验收远远不够。后续需要连续执行中的统计切片或可验证的微体系结构状态恢复，并直接校准baseline与Oracle的**差值/收益误差**。当前三个短窗口尚不能支撑32B/72B/405B完整模型加速比。

## 5. 数据和公式

真机用perf控制FIFO围住GEMV，保存原始CSV、ROI、smaps及资源记录；PIM保存原始summary、配置、事件输入SHA256及全局layout。`verify_evidence.py`在本地从这些原始数据重算，而非相信控制器的汇总数字。

- L1路径代理MPKI = `(STLB_HIT + WALK_COMPLETED)/instructions×1000`，不称精确全部一级miss。
- 退休读写STLB-miss MPKI = 同一组`(miss_loads+miss_stores)/instructions×1000`。
- PTW PKI = `WALK_COMPLETED/instructions×1000`；WCPI = `WALK_ACTIVE/instructions`，不是CPU停顿CPI。
- 缓存miss MPKI = 对应`MEM_LOAD_RETIRED.Ln_MISS/instructions×1000`。
- 每次GEMV时间 = ROI wall_us/2/1000。PMU比率逐次计算后取3次中位数；wall先配对再取5对中位数。
- PIM speedup = baseline周期/Oracle周期；周期减少 = 1−Oracle周期/baseline周期。加权估计先分别求baseline和Oracle的加权周期，再相除。
- 自然tag miss与有效miss分别保留；理想Oracle绕过miss的代价，不保证自然tag计数与baseline相同。独立walk与合并等待分开计数。PIM架构指令可覆盖多页，其MPKI分母不能与x86直接横比。

公开审阅数据为[evidence/native-raw-counts.json](evidence/native-raw-counts.json)、[stride-raw-counts.json](evidence/stride-raw-counts.json)、[segments-raw-counts.json](evidence/segments-raw-counts.json)。最后一份包含全部78项模拟原始关键计数。逐次估计见[segments-comparison.csv](segments-comparison.csv)。全量原始证据保留本地native/sim/stride/segments-evidence目录与服务器独立stage538-sampling-calibration-v1目录；未上传模型或大trace到GitHub。

## 6. 失败、版本和资源

初始42项中，一个绑定CPU4的任务在模拟进度输出之前卡住：两个线程均未观察到CPU时间，SIGKILL待处理，CPU2/6完成40项。控制器又中止了一项。现场核验启动时刻、完整命令、PGID/SID后，仅将该失败任务线程迁到CPU6，进程随即退出。原失败/清理记录保留；只补跑这2项，二进制、输入和布局未改变；未确诊CPU4调度异常的系统根因，未修改系统CPU设置。后续36项只使用CPU2/6。

PIM二进制保持`97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739`。真机重复二进制`65d90e3329ea95c6ed1d3a4a0ea8e931675bbe1b18f9f0814de54024c9e29c67`；padding诊断二进制`eb401890643a48bc5a0adfa96ac9ce38eb49c7fbb395a9ac2fb8bfc0b0f22ec8`。原Stage537验证过的模拟器未重新编译；新native函数通过全部数值/PMU gate，未声称新native二进制做过ASan。

本轮资源上限未提高：合计RSS<8GiB、系统MemAvailable≥32GiB、磁盘≥115GiB、新目录<512MiB、任务swap0、普通地址空间12GiB、每case180秒。真机合计峰值约2.045GiB，模拟合计峰值约0.247GiB。2026-10-28 20:25:44北京时间现场确认无本任务存活进程；本轮新增约127.9MiB，磁盘余约118.9GiB，系统MemAvailable约36.8GiB。快照见[final-snapshot.json](evidence/final-snapshot.json)。未下载完整权重、删除历史或恢复Stage536。
'''
(OUT/'REPORT.md').write_text(text,encoding='utf-8')
provenance={}
for kind in ('native','sim','stride','segments'):
    d=OUT/(kind+'-evidence');v=read(OUT/(kind+'-verified.json'))
    provenance[kind]={'archive_sha256':v['archive_sha256'],'files':v['verified_files'],'manifest':read(d/(kind+'-manifest.json'))}
provenance['native_source']=read(OUT/'native-evidence/native-source.json')
provenance['stride_contract']=read(OUT/'stride-evidence/CONTRACT.json')
provenance['sim_plan']=read(OUT/'segments-evidence/sim-plan.json')
provenance['segments_plan']=read(OUT/'segments-evidence/segments-plan.json')
(OUT/'evidence/provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
failure_root=OUT/'segments-evidence/runs/sim-column-full-0-pim_l1'
failures={f.name:read(f) for f in failure_root.glob('*.json') if f.name in ('launch.json','failure.json','manual-cleanup.json','affinity-cleanup.json')}
aborted=OUT/'segments-evidence/runs/sim-row-history-31-pim_stlb'
failures['aborted_case']={f.name:read(f) for f in aborted.glob('*.json') if f.name in ('launch.json','failure.json','result.json')}
(OUT/'evidence/failure-recovery.json').write_text(json.dumps(failures,indent=2)+'\n')
print('Stage538 report and provenance written')
