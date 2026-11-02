# 32B混合trace来源与采集预算核验

2026-11-02。用户要求先32B，先确定可信混合trace来源和采集可行性。**结论：已确定可追溯的生成路线，但尚无已验收的32B混合trace；现有完整模型采集程序不满足当前资源边界，不准入执行。** 本轮只做官方小型元数据获取、现有小型源码/工具核验、服务器只读资源盘点与离线预算复算。未下载权重、读取旧GGUF/trace载荷、执行模型、构建或启动采集/回放。

## 来源选择和当前实际状态

选择 **Qwen/Qwen2.5-32B-Instruct 官方BF16权重 → 固定版本GGUF转换 → 已有Stage513 llama.cpp/Pin逐指令CPU/PIM捕获 → 原始覆盖/依赖验收 → Stage541整层采样规则**。这是待获得输入的来源路线，不是已经存在或已认证的32B trace。

- 官方模型版本固定 `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，与旧32B形状方案相同。[官方配置](https://huggingface.co/Qwen/Qwen2.5-32B-Instruct/blob/5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd/config.json)：64层，hidden=5120，FFN=27648，40个attention heads、8个KV heads，词表152064，BF16，embedding与lm_head不共享。663字节配置SHA为 `9c6772f138ef9e5b3d1c18f2c87e451bbc01f5f1a4eabb36f9bf4f53829b903e`。
- [官方权重索引](https://huggingface.co/Qwen/Qwen2.5-32B-Instruct/blob/5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd/model.safetensors.index.json)为771个tensor、17个分片。索引SHA `0183543f2e6e40d3d1e863ed0b2a8c9cdaf2ee4045ce724a45cea30e9995a0af`。只获取69 KiB左右的配置/索引/文件列表；每个分片的公开LFS SHA及文件大小保存在[官方元数据](official-metadata.json)，这些是发布方标识，**不是本地权重校验已通过**。
- 当前没有直接可回放的32B CPU/PIM混合输入。Stage539的32B是结构化权重地址序列，不含真实CPU/attention/KV执行，不能转称实测混合trace。已有普通CPU性能记录和矩阵微基准也不能替代它。
- 09:01北京时间仅在已登记的服务器 `/home/xfy/projects/models` 根及其一层子目录做文件名/stat盘点，发现现有0.5B/1.7B/7B/14B等输入，**未发现32B权重**；未递归扫描其它项目或整台机器。详见[主机快照](host-inventory.json)。

## 捕获链路核验

现有运行用llama.cpp基底为 `930e2fa5995789efbf249a8bf61325bb626e417b`，带原PIM/AMX补丁，不能写成未经修改的官方llama.cpp。六个小型工具的当前SHA全部与7B原采集manifest一致：

| 工具 | SHA256 |
|---|---|
| stage513-decode | `f65e3713440196eb6d494bc6522824b57cc132ea7425f57d98d1876e46ee191a` |
| stage513-reference | `0760b74cc4cbf45de967e2e71c26451da12d5a0d6f1e3e3f1ca0e25977337097` |
| Pin 4.4启动器 | `ad8d05780cbd77bd1fee2503c6797c78193a79f37f5dd6ec386804c5fffec323` |
| pim_mix_tracer_v12.so | `742e9a1daa986d58799476a2854603286e8a38795ff02915cc3ec95814bb1616` |
| native_pim_trace.py | `8682095d8194bc42ce73660d58a7d46559914a0aecb2931a7555a303619111e0` |
| check_stage513_capture.py | `d3c46b162fd32a4b27283727d1a2ec62c28427babf8ea631c5f0e7d1cf1a7ed9` |

[源码摘录与身份](source-audit.json)保留具体文件、行号、SHA及已修改源码清单；[历史对照](historical-capture.json)记录6/6一致性。没有重新编译，也不把当前源码快照当作新增的可重复构建认证。

驱动强制CPU执行、应用单线程；完整加载模型并先做prefill，再进入两个teacher-forced decode token的ROI。BF16 GEMV的CPU控制、转换、地址生产者保留，Pin逐条替换规定的PIM指令并读取真实BF16操作数做功能模拟，普通CPU/attention/KV照常执行。不能跳过未选层的数值执行而仍称原全模型采集。

源码另确认：PIM直接使用原权重地址；AMX只复制一个输出panel和输入activation，未发现这条路线需额外复制整套转置权重。对32B、55-token prefill，该AMX临时块公式上界为4,424,704字节，约4.22 MiB；它不包括ggml计算图、Pin、KV和其它运行开销。F32 KV在context256、64层、8 KV heads下的张量容量为128 MiB，实际分配仍需现场验证。

GGUF候选转换器为上述基底的 `convert_hf_to_gguf.py --outtype bf16`，入口源码SHA `e9a1da876330bbce9687541ab31736542a01b4ac43c6686126514a50f122fb7f`。后续还须固定其依赖、tensor映射实现和转换输出清单，核验Qwen2架构、所有矩阵BF16、bias/norm精度、tokenizer与449次GEMV/token合同；**现在没有转换产物，也没有32B数值等价性结果**。不使用量化、GPU offload、随机权重或重复小模型trace绕过预算。

## 采集与回放分别预算

未取得新的资源扩展授权；本核验保守沿用最新Stage541边界：任务树RSS＋RAM工作区<8 GiB、AS12 GiB、MemAvailable≥32 GiB、任务swap=0、RAM工作区<512 MiB、单trace缓存<384 MiB、本地新增trace<8 GiB、服务器新增持久文件0。输入CPU2、回放CPU6的原串行规则不变。旧Stage536的7B/14B专用40 GiB许可不转移给32B；Stage541已结束的72小时活动预算不重开、不当作32B授权。

| 项目 | 核验值 | 含义 |
|---|---:|---|
| 官方BF16 tensor载荷 | 65,527,752,704 B = **61.0275 GiB** | 含embedding等；不是59.575 GiB投影序列，也不是实测RSS |
| 17个safetensors文件总大小 | **61.0276 GiB** | 包含文件头，尚未下载 |
| 全层投影＋lm_head | **59.5752 GiB** | 与Stage539形状合同独立交叉核对一致 |
| embedding | **1.4502 GiB** | 不能在加载预算中遗漏 |
| 服务器物理内存 | **61.2973 GiB** | 操作系统报告MemTotal |
| 现场MemAvailable | **46.0000 GiB** | 保留32 GiB后只有约14 GiB余量；快照不是预留 |
| 现场磁盘空闲 | **99.9099 GiB** | 已低于沿用的115 GiB磁盘保护线；没有清理历史 |
| 常规保留源分片及完整BF16 GGUF | **>122.0529 GiB** | 两份载荷的下界，不含临时文件、元数据和trace；超过当前空闲 |
| 本地完整1+1原始压缩trace | **约12.4177 GiB，估计** | 按7B PIM tile数比例外推，超过8 GiB；不是32B实测或严格上界 |
| 同方法采集时间 | **约2.09小时，估计** | 未计获取/转换，paging、CPU和压缩变化可能显著；不据此通过时限 |

确定性的阻断是地址空间：加载器会对所有GGUF权重文件做完整`mmap`，仅BF16矩阵就需约61 GiB映射，**不可能装入12 GiB AS**；文件映射可回收并不使虚拟地址空间变小。源码默认预取、Linux可用`MAP_POPULATE`，且会实际执行完整prefill/decode；现有程序没有实现并验收8 GiB以内的限驻留读取策略。不能单凭mmap断言RSS必然等于权重，也不能据此宣称RSS会受控。

仅按“权重全部驻留＋KV＋32 GiB系统余量”作容量规划，下界已为93.1525 GiB，尚不含OS/其它项目/Pin等；这不是实测峰值，也不是建议立即提高上限。更严格的8 GiB任务上限仍独立存在。历史7B同链路采集峰值RSS为14.5438 GiB、耗时1664.73秒，证明采集与后续轻量回放是不同资源阶段。旧驱动Pin采集时显式`as_gib=None`，不能把回放AS12 GiB成功当作Pin也通过该限制。

存储也独立阻断：服务器没有已登记32B模型，而新增持久文件上限为0。即使把模型转换放到本地或直接取得BF16 GGUF来免除双份存储，当前服务器采集的模型驻留/映射与零新增持久文件条件仍没有解决。

## 资源条件解决后才可进入的验收顺序

1. 固定模型、转换器与依赖、tokenizer、公开输入合同和输出SHA。使用既有公开prompt/teacher文本，按32B自己的固定tokenizer重新确认55个prompt token与前2个teacher token；不直接假定7B的token ID可复用。范围仍是BF16/F32 KV/context256/单应用线程/1+1，不扩窗口。
2. 先通过32B reference与capture的数值/覆盖检查：每token449次GEMV、31,234,560条PIM；1+1共898次、62,469,120条PIM。保留CPU、attention、KV、实际PC/VA和原生产者依赖。有限输出和形状覆盖通过仍不等同严格数值等价，应单列两种状态。
3. 如采用“边采集边筛选”，需先实现有背压、短写/断线处理、增量SHA和容量守卫的流式收集；维护全64层与两个token的PC/VA页区间和原始指令计数，只把选定窗口正文传回本地。现有Stage541是读取既有完整trace，**还不是这个在线捕获过滤器**。该改动只可能减小trace保存量，不免除完整模型执行。
4. 保留既定代表层1/11/32/53/64、entry与head_tail；连续前1/4层预热，必要时跨token。按原序号、真实边界和同一全局页清单验收，不能把逻辑五层拼接成相邻执行或复用同一小块VA。样本大小、384 MiB缓存和8 GiB合计上限必须再测；本轮没有宣称已满足。
5. 获得合格输入后才评估32B回放自身的页表/布局/驻留开销，建立各单元自己的baseline，保持full_pages、2组、96周期、128B及原流量抽象。不能直接沿用7B的布局SHA、baseline或校准结论。32B加权代表性和微小收益分辨率仍待检验，保留已有7B预取校准失败。

若要保留当前采集软件，可另行落实具备相同CPU指令能力的采集环境及明确的模型存储、AS、RSS、系统余量和Pin预算，再把有来源链的样本交回本机；本轮没有可用的外部采集主机或现成trace。另一条路线是研究受限驻留/分段加载，但它会涉及加载器、VA连续性和采集口径，不能作为无条件修复直接上正式实验；保存原全模型VA通常仍需要大AS。量化或GPU采集会改变实验定义，不作为同口径替代。

## 验证、失败与复现

[离线核验脚本](../../experiments/qwen32b-capture-readiness/assess.py)仅读取≤256 KiB的指定JSON元数据，输出[预算与准入结果](budget.json)。已核对17个分片、官方公开LFS标识、索引/文件大小关系、旧32B独立形状合同、6个历史工具SHA和全部预算算术。**资源准入失败是本轮可行性结论，不是已启动32B实验失败。**

源码检索初次因服务器没有rg而失败，改用限定目录/后缀/小文件大小的Python只读检查；预算脚本初次指向未生成的experiments合同路径，改为已验收reports/evidence路径后通过。没有因此安装软件、改变实验定义或尝试启动模型。原始重复源码摘录留在本地忽略文件中，Git只保存紧凑证据、脚本、报告和日志。

复现命令：`python -B experiments/qwen32b-capture-readiness/assess.py`。这不会连接服务器、下载权重或启动任何实验。主机快照会随时间变化；任何未来准入前必须重新只读核验。当前决策为 `DO_NOT_LAUNCH`。

## 发布状态

2026-11-02：内容已本地提交 `2fb0f217858c87b3f68c5fb0fde60a41a6bf1b59`，分支 `codex/pim-vecmat-20261028`。两次普通push分别遇到HTTP低速超时和GitHub 443连接失败，随后独立ls-remote也连接失败。最后一次成功远端核验为本轮提交之前的 `70c3d0b269313d40f09318148dc8e946aac15377`。**本地已保存、GitHub未同步**；本次发布失败回执另作本地追加提交，不把缓存远端引用当作当前现场证明。
