# PIM GEMV Trace Stack

本仓库生成面向地址翻译研究的、可解释的PIM GEMV指令trace。当前设计只保留普通row-major权重矩阵；软件仅将`lda`向上补齐到32个BF16的倍数，保证每个固定K块可以安全读取64B，不改变矩阵元素顺序。

## 数学与ISA约定

- 完整计算为矩阵—向量乘：`y[M] = W[M,K] * x[K]`。
- Weight、vector和最终result为BF16；跨K tile的累加为FP32。
- 一条PIM指令固定处理一个名义32×32 weight tile和一个32-BF16 vector block。
- `valid_rows/valid_cols`只屏蔽M/K尾块，不改变固定计算粒度。
- lowering固定为M-major：完成一个输出tile的全部K tile后，再进入下一个输出tile。
- PIM指令只有matrix和vector两个VA输入；result VA不属于PIM指令。
- 单个rolled GEMV内核中的动态`(mb,kb)`实例执行同一个静态PIM指令位置。PC标识代码位置，不标识tile。
- 每条PIM指令显式读写架构寄存器`PACC0`：

```text
PACC0 <- PACC0 + FP32(W_tile(BF16) * x_tile(BF16))
```

`PACC0`是架构可见的1024-bit寄存器：32 lanes × FP32 = 128B。

## Row-major权重存储

框架看到普通的`W[M,K]`。运行时分配：

```text
lda = ceil(K/32)*32
storage = W[M,lda]
```

其中`W[:,0:K]`保持普通row-major顺序，`W[:,K:lda]`为K尾部的零填充。CPU可以使用公开的`lda`直接读取同一份权重。

一条动态PIM指令`(mb,kb)`携带的matrix基地址为：

```text
matrix_va = W_base + ((mb*32)*lda + kb*32)*2
vector_va = x_base + kb*64
```

硬件根据配置中的row stride派生各行地址：

```text
row_va[p] = matrix_va + p*lda*2,  p=0..valid_rows-1
```

每个有效行读取一个64B段。K尾块仍读取一个完整64B段并使用`valid_cols`屏蔽补零元素。M尾块只启用`valid_rows`个行段。

软件栈不声称VA→PA翻译自动实现DDR5 Channel/Bank placement。扩展AiM硬件必须提供stride-aware PIM区域映射，把这些派生行段送往规定的并行bank/datapath；本仓库研究的是这些VA产生的翻译行为。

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

    pacc.store.bf16 y[mb], PACC0
```

| 指令 | 架构效果 | 内存操作数 |
|---|---|---|
| `pacc.zero PACC0` | `PACC0←0` | 无 |
| `pacc.load.bf16 PACC0,y` | `PACC0←BF16_to_FP32(y)` | 读result，仅beta=1 |
| `pim.gemv.acc PACC0,W,x,cfg` | FP32乘加后提交PACC0 | 读matrix、vector |
| `pacc.store.bf16 y,PACC0` | `y←FP32_to_BF16(PACC0)` | 写result |

不存在`INIT/ACC/FINAL/SINGLE`四种PIM阶段。PACC的初始化、累加和写回由独立架构指令及真实寄存器依赖表达。

## PC与地址推进

定义：

```text
M_tiles = ceil(M/32)
K_tiles = ceil(K/32)
m0 = mb*32
k0 = kb*32
```

一个动态PIM实例对应：

```text
nominal x block = x_pad[k0:k0+32]
nominal W tile  = W[m0:m0+32,k0:k0+32]
PACC0 position  = y_partial[m0:m0+32]
```

推进规律：

```text
同一个mb内：
    PIM PC保持不变
    matrix基地址沿K方向每次+64B
    每个matrix row substream也沿K方向每次+64B
    vector每次+64B
    PACC0反复更新

进入下一个mb：
    上一块PACC0写回y
    vector回到base
    matrix进入接下来的32行
    y位置+64B
```

同一PC只限定于同一编译后的静态指令位置。混合workload中，共享同一library kernel的调用可以复用PC；不同静态kernel位置必须使用不同PC。`mb/kb/row_id`是离线解释标签，不能作为预取器的隐藏输入。

## 单shape生成

```bash
python -m pimstack generate \
  --m 11008 \
  --k 4096 \
  --page-policy 4k \
  --address-mode replay \
  --mmu-profile configs/xeon6_mmu_baseline.json \
  --output artifacts/ffn_up.jsonl
```

小shape可增加`--check`做BF16数值校验：

```bash
python -m pimstack generate --m 37 --k 65 --check --output artifacts/tail_row_major.jsonl
```

每次生成六个文件：

| 文件 | 内容 |
|---|---|
| `*.jsonl` | PACC/PIM架构事件、VA及页面足迹 |
| `*.pim.s` | 静态循环及动态PC/W/x/y/PACC推进 |
| `*.pcmap.csv` | 每个动态指令实例的位置与寄存器效果 |
| `*.accesses.csv` | 每行一个事件×访存段×页面交集 |
| `*.explain.json` | 地址delta、事件数、页面数和示例 |
| `*.manifest.json` | shape、布局、文件和MMU参数快照 |

`*.pim.s`是研究用伪ISA，不是Xeon 6原生x86反汇编。

## 不同shape用例

```bash
python -m pimstack suite --config configs/gemv_disassembly_cases.json
```

该配置覆盖单K tile、多个K tile、M/K尾块、长循环以及4KB/2MB页面。只生成row-major trace。

## 大模型shape批量生成

```bash
python -m pimstack suite --config configs/xeon6_trace_suite.json
```

配置包含`4096×4096`、`11008×4096`、`4096×11008`和`4103×4097`，覆盖4KB/2MB/1GB页面。

## Xeon 6服务器部署

```bash
git clone https://github.com/fallsnow383hust-spec/pim-gemv-stack.git
cd pim-gemv-stack
bash scripts/setup_server.sh
source .venv/bin/activate
bash scripts/generate_server_traces.sh
```

服务器探测信息与论文MMU参数严格分开。`configs/xeon6_mmu_baseline.json`保存论文模型，不宣称由Xeon 6自动探测得到。

## MMU baseline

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

## 当前地址规律

- 单个rolled内核中的PIM实例复用一个静态PC。
- matrix基地址在同一mb内每次增加64B；进入下一mb时跳到接下来的32行。
- 一条PIM指令派生`valid_rows`个matrix段，段间距为`lda*2`。
- 对大模型K值，`lda*2`通常大于4KB，因此一条指令可同时涉及接近32个不同weight页面。
- 同一个row substream随kb每次增加64B，会在多个连续kb中复用同一页面，然后周期性换页。
- vector每次增加64B，进入下一mb时复位，且在所有M tile间重复使用。
- result只在PACC load/store处访问，不是主要PIM翻译压力来源。
- 预取分析应按`(PC,operand,row/substream)`解释，不能把一个PC错误地当成一个tile。

## 代码结构

```text
pimstack/storage.py      row-major+lda权重存储
pimstack/cpu_backend.py  CPU读取同一row-major权重的功能后端
pimstack/plan.py         M-major lowering、PC与PACC语义
pimstack/runtime.py      架构事件、VA、派生行地址及页面足迹
pimstack/assembly.py     PC/W/x/y/PACC动态伪汇编
pimstack/report.py       PC map、访问CSV和解释报告
pimstack/trace.py        JSONL trace schema
pimstack/vm.py           4KB/2MB/1GB映射和四级页表索引
```

## 当前边界

- 没有真实PIM硬件，因此不执行真实AiM命令。
- 没有实现DDR5 PA→Channel/Bank/Row/Column映射。
- 没有建模page fault。
- 当前是单GEMV PIM事件trace，不是包含全部CPU指令和其他大模型算子的完整ChampSim trace。
- 当前Python translation模拟器只回放PIM matrix/vector翻译；PACC load/store事件已保存在trace中。
- PIM向架构PACC0提交128B FP32结果的链路延迟和带宽尚未建模。
