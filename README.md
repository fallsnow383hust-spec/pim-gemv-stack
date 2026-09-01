# PIM GEMV Trace Stack

本仓库生成面向地址翻译研究的、可解释的 PIM GEMV 指令 trace。当前版本只负责软件 lowering、packed weight、CPU/PIM 功能正确性和访存足迹；不设计或评估 translation prefetcher。

## 当前架构约定

- 数学语义：`y[M] = W[M,K] * x[K]`。
- Weight、vector 和 result 为 BF16，内部累加为 FP32。
- 一条宏指令固定消费一个 `32×32` weight tile 和一个32元素 vector tile，产生32元素 result tile。
- `valid_rows` 表示尾块中有效的 M/output 行数；`valid_cols` 表示有效的 K/reduction 列数。它们只用于尾块屏蔽，不允许任意计算粒度。
- lowering 固定为 M-major：一个输出tile的全部K tile完成后，再处理下一个输出tile。
- `INIT/ACC/FINAL/SINGLE` 明确FP32累加器的生命周期。
- 指令携带 matrix、vector、result 三个虚拟地址；地址翻译后怎样映射到DDR5 Channel/Bank/Row/Column不属于当前trace栈。

## Weight packing

布局ID为：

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

## 指令阶段与真实内存足迹

每条指令总是读取：

```text
matrix：2048B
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
  --page-policy 4k \
  --address-mode replay \
  --mmu-profile configs/xeon6_mmu_baseline.json \
  --output artifacts/ffn_up.jsonl
```

小shape可以增加 `--check`，生成随机BF16数据并对比CPU packed-GEMM与PIM lowering的结果：

```bash
python -m pimstack generate --m 37 --k 65 --check --output artifacts/tail.jsonl
```

每次生成五个互相关联的文件：

| 文件 | 内容 |
|---|---|
| `*.jsonl` | 完整PIM动态指令、VM映射和逐操作数页面足迹 |
| `*.pim.s` | 可读伪汇编；通过 `seq` 与JSONL一一对应 |
| `*.accesses.csv` | 每行一个“指令×操作数×页面”访问，便于脚本分析 |
| `*.explain.json` | stride、重复模式、字节数、页引用数和汇编/trace示例 |
| `*.manifest.json` | shape、布局、文件路径、分配地址和MMU参数快照 |

`*.pim.s` 是研究用伪ISA汇编，不是Xeon 6能够直接执行的x86机器码。服务器实际执行的是lowering和trace generator。

## 批量生成不同shape和页面大小

默认suite包含：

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
artifacts/server_runs/xeon6_traces_v3/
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

在M-major lowering和当前packed布局下：

- Matrix VA每条指令增加2048B，形成连续扫描。
- Vector VA以64B为步长扫描K，进入下一个M tile时回到vector base。
- Result VA在同一个M tile的所有K操作中不变，然后增加64B。
- `beta=0`时，result只在FINAL/SINGLE形成真实内存写足迹。
- 每个4KB页面通常容纳两个2048B matrix tile。

这种布局意味着普通next-page行为会是将来预取实验的重要强baseline。当前版本不人为使用低效row-major gather来制造更多TLB miss。

## 代码结构

```text
pimstack/packing.py      32×32 tile-major packing和地址公式
pimstack/cpu_backend.py  CPU读取同一packed权重的功能后端
pimstack/plan.py         M-major GEMV lowering和INIT/ACC/FINAL语义
pimstack/runtime.py      绑定VA、实际内存足迹和页面覆盖
pimstack/assembly.py     一一对应的PIM伪汇编
pimstack/report.py       CSV和可解释性报告
pimstack/trace.py        JSONL schema v3
pimstack/vm.py           4KB/2MB/1GB映射和四级页表索引
pimstack/pipeline.py     单shape与suite生成入口
```

## 当前边界

- 没有真实PIM硬件，因此不执行真实AiM命令。
- 没有实现DDR5物理地址到Channel/Bank/Row/Column的映射。
- 没有实现高性能Xeon 6 AMX/AVX-512 packed-GEMM kernel；现有CPU后端用于功能验证。
- 没有建模page fault；PIM buffer被假定已驻留并具有合法页表项。
- 没有运行或选择translation prefetcher。
