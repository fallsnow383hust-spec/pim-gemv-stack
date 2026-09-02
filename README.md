# PIM GEMV Trace Stack

本仓库生成面向地址翻译研究的、可解释的 PIM GEMV 指令 trace。当前版本提供 `packed` 与 `row-major` 两条可比较的软件路径，负责 lowering、CPU/PIM 功能正确性和真实 VA 访存足迹；不设计或评估 translation prefetcher。

## 当前架构约定

- 数学语义：`y[M] = W[M,K] * x[K]`。
- Weight、vector 和 result 为 BF16，内部累加为 FP32。
- 一条宏指令固定消费一个 `32×32` weight tile 和一个32元素 vector tile，产生32元素 result tile。
- 软件按框架常用的 `W[M,K]` 描述矩阵；PU `p` 做 `W[m0+p,k0:k0+32]·x`。若硬件ISA把它表述为“每个PU负责一列”，则ISA看到的是转置视图 `A=W_tile^T`：**framework的一行就是ISA的一列**，两种说法计算完全相同。
- `valid_rows` 表示尾块中有效的 M/output 行数；`valid_cols` 表示有效的 K/reduction 列数。它们只用于尾块屏蔽，不允许任意计算粒度。
- lowering 固定为 M-major：一个输出tile的全部K tile完成后，再处理下一个输出tile。
- `INIT/ACC/FINAL/SINGLE` 明确FP32累加器的生命周期。
- 指令携带 matrix、vector、result 三个虚拟基地址。matrix 内部的32个PU地址由配置中的 `matrix_row_stride_bytes` 推导，不能因为ISA只携带一个基址就在MMU实验中忽略这些派生地址。
- 地址翻译后怎样映射到DDR5 Channel/Bank/Row/Column不属于当前trace栈；两版分别公开自己的PU placement contract，供后续AiM硬件模型实现。

## 两种 weight layout

两版使用相同的 GEMV 数学、M-major 指令顺序、INIT/ACC/FINAL 语义和指令数量，只改变 `W[M,K]` 的存储布局及一条指令的矩阵 VA 足迹。

### packed 版

布局ID：

```text
PIM_TILE_M32K32_ROW_INNER_V1
```

外层将 `W[M,K]` 保存成连续的32×32 tile：

```text
W00, W01, W02, ..., W10, W11, W12, ...
```

tile内部仍是普通row-major，不做软件Bank/PU swizzle。地址公式为：

```text
matrix_tile_va = packed_base + (mb*K_tiles + kb)*2048
vector_tile_va = vector_base + kb*64
result_tile_va = result_base + mb*64
```

CPU可以读取同一份packed weight，但必须使用理解该tile布局的CPU kernel，不能把裸指针直接当作普通row-major矩阵传给标准BLAS。本仓库的 `cpu_gemm_from_packed()` 是功能正确性后端，不是Xeon 6性能优化内核。

对一条指令而言，2KB tile 被解释成32个连续64B lane：

```text
PU p → matrix_tile_va + p*64
```

软件只保证这个VA布局。allocator/DRAM mapping仍要保证这些lane处于PIM可访问区域，并按照扩展AiM的规则映射到并行PU；packing不会自行改写物理地址映射函数。

### 不 packing 的 row-major 版

布局ID：

```text
PIM_ROW_MAJOR_LDA32_V1
```

权重保持普通 `W[M,lda]` row-major。仅把 `lda` 向上补齐到32个BF16的倍数，使每个K chunk都是安全的64B区域；这属于常规leading-dimension padding，不是tile重排：

```text
lda = ceil(K/32)*32
matrix_tile_va = row_major_base + ((mb*32)*lda + kb*32)*2
PU p lane VA   = matrix_tile_va + p*lda*2
```

因此CPU可把该buffer当成普通row-major矩阵，按公开的 `lda` 交给支持leading dimension的BLAS/kernel。PIM侧则需要一个明确的**stride-aware PIM-region mapping**，把32个跨行lane送到32个并行PU。这是row-major版的硬件扩展假设，而不是地址翻译器自动保证的性质。

`valid_cols` 屏蔽K尾部的padding，`valid_rows`屏蔽M尾块中不存在的PU lane。二者不改变固定32×32计算粒度。

### 公平比较原则

| 项目 | packed | row-major |
|---|---|---|
| 逻辑矩阵 | `W[M,K]` | `W[M,K]` |
| PIM宏指令数/阶段 | 相同 | 相同 |
| CPU读取方式 | tile-aware kernel | 普通row-major + `lda` |
| 一条指令的matrix足迹 | 1个连续段，`valid_rows*64B`（满块2048B） | `valid_rows`个64B跨行段 |
| PU地址推导stride | 64B | `lda*2` B |
| DRAM mapping要求 | 连续lane placement contract | stride-aware placement contract |

本trace栈比较的是两种合法软件/硬件接口下的translation行为，不声称它们可以在完全相同、未经配置的DRAM mapping上直接互换。

## 指令阶段与真实内存足迹

每条指令总是读取一个32×32逻辑weight tile和一个32元素vector tile，但matrix的VA段形态随布局不同：

```text
packed matrix：1个连续段，valid_rows × 64B（满块2048B）
row-major matrix：valid_rows × 64B，stride=lda_bytes
vector：64B
```

Result行为为：

| 阶段 | beta=0 | beta=1 |
|---|---|---|
| INIT | 不访问result | 读取初始result |
| ACC | 不访问result | 不访问result |
| FINAL | 写回BF16 result | 写回BF16 result |
| SINGLE | 写回BF16 result | 读改写result |

中间FP32 partial sum留在逻辑累加缓冲区中，不产生虚拟内存足迹。

## 单个shape生成

```bash
python -m pimstack generate \
  --m 11008 \
  --k 4096 \
  --weight-layout packed \
  --page-policy 4k \
  --address-mode replay \
  --mmu-profile configs/xeon6_mmu_baseline.json \
  --output artifacts/ffn_up.jsonl
```

小shape可以增加 `--check`，生成随机BF16数据并对比对应CPU layout后端与PIM lowering的结果：

```bash
python -m pimstack generate --m 37 --k 65 --weight-layout packed --check --output artifacts/tail_packed.jsonl
python -m pimstack generate --m 37 --k 65 --weight-layout row-major --check --output artifacts/tail_row_major.jsonl
```

每次生成五个互相关联的文件：

| 文件 | 内容 |
|---|---|
| `*.jsonl` | 完整PIM动态指令、VM映射和逐操作数页面足迹 |
| `*.pim.s` | 可读伪汇编；通过 `seq` 与JSONL一一对应 |
| `*.accesses.csv` | 每行一个“指令×访存段×页面”访问；含layout、PU、stride和页表索引 |
| `*.explain.json` | stride、重复模式、字节数、页引用数和汇编/trace示例 |
| `*.manifest.json` | shape、布局、文件路径、分配地址和MMU参数快照 |

`*.pim.s` 是研究用伪ISA汇编，不是Xeon 6能够直接执行的x86机器码。服务器实际执行的是lowering和trace generator。

## 批量生成不同shape和页面大小

默认suite对每个shape同时生成 `packed` 和 `row-major`，并包含：

- `4096×4096`；
- `11008×4096`；
- `4096×11008`；
- 带M/K尾块的 `4103×4097`；
- 4KB主实验；
- 2MB和1GB sensitivity。

运行：

```bash
python -m pimstack suite --config configs/xeon6_trace_suite.json
```

输出位于：

```text
artifacts/server_runs/xeon6_traces_v4/
```

文件名显式带布局，例如：

```text
llama_ffn_up_m11008_k4096_packed_4k.jsonl
llama_ffn_up_m11008_k4096_row_major_4k.jsonl
```

## Xeon 6服务器部署

```bash
git clone https://github.com/fallsnow383hust-spec/pim-gemv-stack.git
cd pim-gemv-stack
bash scripts/setup_server.sh
source .venv/bin/activate
bash scripts/generate_server_traces.sh
```

脚本同时保存：

- `lscpu`；
- Linux kernel；
- base page size；
- huge-page状态；
- NUMA拓扑。

模型中的MMU参数来自 `configs/xeon6_mmu_baseline.json`。这些是论文建模参数，不宣称由服务器硬件自动探测得到。

## MMU主baseline

| 组件 | 参数 |
|---|---|
| Page table | x86-64四级radix；4KB主实验 |
| L1 ITLB | 128 entries，8-way，1 cycle，4 MSHR |
| L1 DTLB | 64 entries，4-way，1 cycle，4 MSHR |
| STLB | 1536 entries，6-way，8 cycles，4 MSHR |
| PTW | 最多4个并发miss；每周期启动1个walk |
| PSC | 三层split，2 cycles；PML4 2-entry FA、PDP 4-entry FA、PD 32-entry 4-way |
| Translation prefetch buffer | 64 entries，FA，2 cycles；当前只记录参数，不运行预取策略 |
| Replacement | LRU主baseline；pseudo-LRU sensitivity |
| Page size | 4KB主实验；2MB/1GB sensitivity |
| PTE line | 64B，即8个8B PTE |

JSONL和CSV中的每个page reference都包含：

```text
VPN、PFN、page offset、PML4/PDP/PD/PT index、
terminal level、terminal PTE cache-line和slot
```

## 地址规律

在M-major lowering下：

- packed Matrix VA每条指令增加2048B，形成连续扫描；4KB页通常容纳两个tile。
- row-major在同一个M tile内，matrix基址随kb增加64B；每个PU实际访问 `base+p*lda_bytes`，一条指令可能同时涉及很多4KB页。进入下一个M tile后基址跳过32整行。
- Vector VA以64B为步长扫描K，进入下一个M tile时回到vector base。
- Result VA在同一个M tile的所有K操作中不变，然后增加64B。
- `beta=0`时，result只在FINAL/SINGLE形成真实内存写足迹。

packed版本使next-page成为重要强baseline；row-major版本则产生可由 `mb/kb/pu_id/lda` 完整解释的多流/跨页模式。两者一起用于判断预取收益来自机制本身，还是来自软件预先连续化。

## 代码结构

```text
pimstack/packing.py      packed与row-major+lda两种持久权重布局
pimstack/cpu_backend.py  CPU读取两种权重布局的功能后端
pimstack/plan.py         M-major GEMV lowering和INIT/ACC/FINAL语义
pimstack/runtime.py      绑定VA、实际内存足迹和页面覆盖
pimstack/assembly.py     一一对应的PIM伪汇编
pimstack/report.py       CSV和可解释性报告
pimstack/trace.py        JSONL schema v4
pimstack/vm.py           4KB/2MB/1GB映射和四级页表索引
pimstack/pipeline.py     单shape与suite生成入口
```

## 当前边界

- 没有真实PIM硬件，因此不执行真实AiM命令。
- 没有实现DDR5物理地址到Channel/Bank/Row/Column的映射；packed与row-major的PU mapping contract必须在后续AiM模型中分别实现和验证。
- 没有实现高性能Xeon 6 AMX/AVX-512 packed-GEMM kernel；现有CPU后端用于功能验证。
- 没有建模page fault；PIM buffer被假定已驻留并具有合法页表项。
- 没有运行或选择translation prefetcher。
