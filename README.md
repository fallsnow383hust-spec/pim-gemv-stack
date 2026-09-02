# PIM GEMV Trace Stack

本仓库生成面向地址翻译研究的、可解释的PIM GEMV指令trace。它提供`packed`与`row-major`两条软件路径，负责M-major lowering、架构寄存器语义、CPU/PIM功能校验和真实VA访存足迹；当前版本不选择或宣称任何translation prefetcher。

## 当前数学与ISA约定

- 完整计算为矩阵—向量乘：`y[M] = W[M,K] * x[K]`。
- Weight、vector和最终result为BF16；跨K tile的累加始终为FP32。
- 一条PIM指令固定读取一个32×32 weight tile和一个32-BF16 vector block。
- `valid_rows/valid_cols`只屏蔽M/K尾块，不改变固定计算粒度。
- lowering固定为M-major：完成一个输出tile的全部K tile后，再进入下一个输出tile。
- PIM指令只有matrix和vector两个VA输入；`result_va`不是PIM指令操作数。
- 当前lowering采用普通的rolled双层循环：单个编译后GEMV内核中，所有动态`(mb,kb)`实例执行同一个静态PIM指令位置，当前伪PC为`0x401000`。PC标识代码位置，不标识某个tile。
- 每条PIM指令显式读写架构寄存器`PACC0`，并在完成时提交新的32×FP32结果：

```text
PACC0 <- PACC0 + FP32(W_tile(BF16) * x_tile(BF16))
```

`PACC0`是一个架构可见的1024-bit寄存器：32 lanes × FP32 = 128B。它不是PIM侧隐藏累加缓冲区。

## 架构寄存器lowering

每个M tile执行：

```text
for mb in [0, M_tiles):
    if beta == 0:
        pacc.zero PACC0
    else:
        pacc.load.bf16 PACC0, y[mb]

    for kb in [0, K_tiles):
        pim.gemv.acc PACC0, matrix[mb,kb], x[kb], cfg
        # 每次均将更新后的32×FP32 PACC0提交到架构状态

    pacc.store.bf16 y[mb], PACC0
```

因此没有`INIT/ACC/FINAL/SINGLE`四种PIM阶段，也没有三个或四个PIM PC。累加器生命周期由显式寄存器指令和寄存器依赖表达：

| 指令 | 架构效果 | 内存操作数 |
|---|---|---|
| `pacc.zero PACC0` | `PACC0←0` | 无 |
| `pacc.load.bf16 PACC0,y` | `PACC0←BF16_to_FP32(y)` | 读result，仅beta=1 |
| `pim.gemv.acc PACC0,W,x,cfg` | FP32乘加后提交PACC0 | 读matrix、vector |
| `pacc.store.bf16 y,PACC0` | `y←FP32_to_BF16(PACC0)` | 写result |

同一M tile内，所有PIM指令对`PACC0`形成真实的read-after-write依赖链。后续乱序核模型必须保留这条依赖，不能把不同K tile错误地当作完全独立操作。

## x、W、y和PC的推进

定义：

```text
M_tiles = ceil(M/32)
K_tiles = ceil(K/32)
m0 = mb*32
k0 = kb*32
```

一个动态PIM实例访问：

```text
nominal vector block = x_pad[k0:k0+32]              # 始终32 BF16
active vector values = x[k0:min(K,k0+32)]
nominal matrix tile  = W_tile[m0:m0+32,k0:k0+32]
active matrix values = W[m0:min(M,m0+32),k0:min(K,k0+32)]
architectural result = PACC0中的y_partial[m0:min(M,m0+32)]
```

推进规律：

```text
同一个mb内：
    动态实例反复执行同一个PIM loop-body PC 0x401000
    x沿K方向每次前进64B
    W进入下一个K tile
    y内存不访问，PACC0反复更新

进入下一个mb：
    先将上一块PACC0转换成BF16写入y
    x回到vector base
    W进入下一个M tile
    y位置前进32个BF16，即64B
```

这里的“同一个PC”只限定于**同一个编译后的静态指令位置**。它不是给所有模型、所有层和所有kernel强行指定的全局PC：混合workload中，若多个层调用同一份共享library kernel，它们可以自然复用该PC；若编译器生成了不同的静态kernel或不同调用路径，则必须分配不同PC。`mb/kb`是动态分析标签，不是ISA中的新PC。

例如`M=37,K=65`：

```text
PACC_ZERO       y_partial[0:32]
PC_PIM kb=0     W[0:32,0:32]   x[0:32]   -> PACC0
PC_PIM kb=1     W[0:32,32:64]  x[32:64]  -> PACC0
PC_PIM kb=2     W[0:32,64:65]  x[64:65]  -> PACC0
PACC_STORE      PACC0 -> y[0:32]

PACC_ZERO       y_partial[32:37]
PC_PIM kb=0     W[32:37,0:32]  x[0:32]   -> PACC0
PC_PIM kb=1     W[32:37,32:64] x[32:64]  -> PACC0
PC_PIM kb=2     W[32:37,64:65] x[64:65]  -> PACC0
PACC_STORE      PACC0 -> y[32:37]
```

最后一个K块的物理命名仍是`x_pad[64:96]`和32×32名义矩阵tile，只是`valid_cols=1`。

## 两种weight layout

两版使用相同的数学、M-major顺序、单PIM PC和PACC寄存器语义，只改变W的存储布局和矩阵VA足迹。

### Packed

外层按`(mb,kb)`存放连续32×32 tile：

```text
W00, W01, W02, ..., W10, W11, W12, ...

matrix_tile_va = packed_base + (mb*K_tiles + kb)*2048
vector_tile_va = vector_base + kb*64
```

tile内部保持普通row-major。一个满tile形成一个连续2048B矩阵区域。CPU可以读取同一份packed权重，但必须使用理解该tile布局的kernel，不能把裸指针直接交给普通row-major BLAS。

### Row-major

权重保持普通`W[M,lda]`，只将`lda`补齐到32个BF16的倍数：

```text
lda = ceil(K/32)*32
matrix_tile_va = row_major_base + ((mb*32)*lda + kb*32)*2
derived row p  = matrix_tile_va + p*lda*2
vector_tile_va = vector_base + kb*64
```

CPU可以按照公开的`lda`把它当作普通row-major矩阵。PIM侧需要stride-aware区域映射。软件栈不宣称packing或VA→PA翻译会自动实现DDR5 Bank/Channel placement。

| 项目 | packed | row-major |
|---|---|---|
| 逻辑矩阵 | `W[M,K]` | `W[M,K]` |
| PIM PC和指令数 | 相同 | 相同 |
| PACC语义 | 相同 | 相同 |
| matrix足迹 | 一个连续区域，满块2048B | `valid_rows`个64B跨行段 |
| CPU读取 | tile-aware kernel | 普通row-major + lda |

## 单shape生成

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

小shape可增加`--check`做BF16数值校验：

```bash
python -m pimstack generate --m 37 --k 65 --weight-layout packed --check --output artifacts/tail_packed.jsonl
python -m pimstack generate --m 37 --k 65 --weight-layout row-major --check --output artifacts/tail_row_major.jsonl
```

每次生成六个文件：

| 文件 | 内容 |
|---|---|
| `*.jsonl` | 按`event_seq`排列的PACC和PIM架构事件、VA和页面足迹 |
| `*.pim.s` | 静态循环及动态PC/W/x/y/PACC推进 |
| `*.pcmap.csv` | 每个动态指令实例的PC、W、x、y位置和寄存器效果；同一PC可出现多行 |
| `*.accesses.csv` | 每行一个事件×访存段×页面交集 |
| `*.explain.json` | 地址delta、事件数、字节数、页面数和示例 |
| `*.manifest.json` | shape、布局、文件和MMU参数快照 |

`*.pim.s`是研究用伪ISA，不是Xeon 6原生x86反汇编。

## 不同shape反汇编用例

```bash
python -m pimstack suite --config configs/gemv_disassembly_cases.json
```

该配置覆盖：

- 单个K tile；
- 两个K tile；
- 同一PIM PC多次循环；
- M/K尾块；
- packed/row-major；
- 4KB/2MB页面。

输出位于`artifacts/disassembly_cases/`。页面大小只改变VPN足迹，不改变PC和W/x/y推进。

## 大模型shape批量生成

```bash
python -m pimstack suite --config configs/xeon6_trace_suite.json
```

默认包含`4096×4096`、`11008×4096`、`4096×11008`和带尾块的`4103×4097`，同时覆盖两种layout和4KB/2MB/1GB页面。

## Xeon 6服务器部署

```bash
git clone https://github.com/fallsnow383hust-spec/pim-gemv-stack.git
cd pim-gemv-stack
bash scripts/setup_server.sh
source .venv/bin/activate
bash scripts/generate_server_traces.sh
```

服务器探测信息与论文MMU建模参数严格分开。`configs/xeon6_mmu_baseline.json`保存的是论文模型，不宣称由Xeon 6自动探测得到。

## MMU主baseline

| 组件 | 参数 |
|---|---|
| Page table | x86-64四级radix；4KB主实验 |
| L1 ITLB | 128 entries，8-way，1 cycle，4 MSHR |
| L1 DTLB | 64 entries，4-way，1 cycle，4 MSHR |
| STLB | 1536 entries，6-way，8 cycles，4 MSHR |
| PTW | 最多4个并发miss；每周期启动1个walk |
| PSC | 三层split，2 cycles；PML4 2-entry FA、PDP 4-entry FA、PD 32-entry 4-way |
| Translation prefetch buffer | 64 entries，FA，2 cycles；当前只记录参数 |
| Replacement | LRU主baseline；pseudo-LRU sensitivity |
| Page size | 4KB主实验；2MB/1GB sensitivity |
| PTE line | 64B，即8个8B PTE |

## 地址规律

- 单个rolled GEMV内核的PIM实例复用一个静态PC；PC流本身不编码`mb/kb`或first/middle/last阶段。
- 预取分析不能只写“PC对应某个tile”。应按`(PC, operand)`拆开matrix/vector流；row-major矩阵还要按派生row substream解释。`*.explain.json`同时给出base-address delta和`pc_operand_segment_deltas`。
- packed矩阵VA通常每条增加2048B；4KB页通常容纳两个满tile。
- row-major在同一M tile内matrix基址每次增加64B，派生矩阵段按`lda*2`分布。
- vector VA每次增加64B，进入下一M tile时复位。
- result不是PIM操作数；beta=0时每个M tile只有一次PACC store，beta=1时另有一次PACC load。
- PACC0形成跨K tile的架构寄存器依赖，后续乱序模拟必须显式建模。

## 代码结构

```text
pimstack/packing.py      packed与row-major+lda权重布局
pimstack/cpu_backend.py  CPU读取两种布局的功能后端
pimstack/plan.py         rolled-kernel PC模型、PACC寄存器、M-major lowering
pimstack/runtime.py      架构事件、VA、页面足迹和功能执行
pimstack/assembly.py     PC/W/x/y/PACC动态伪汇编
pimstack/report.py       PC map、access CSV和解释报告
pimstack/trace.py        JSONL schema v5
pimstack/vm.py           4KB/2MB/1GB映射和四级页表索引
```

## 当前边界

- 没有真实PIM硬件，因此不执行真实AiM命令。
- 没有实现DDR5 PA→Channel/Bank/Row/Column映射。
- 没有实现高性能Xeon 6 AMX/AVX-512 packed-GEMM kernel。
- 没有建模page fault。
- 当前Python translation模拟器只回放PIM matrix/vector翻译；PACC load/store事件已保存在trace中，供后续完整乱序核模型使用。
- PIM每次向架构PACC0提交128B FP32结果所需的返回链路延迟和带宽尚未建模，后续系统实验必须加入。
