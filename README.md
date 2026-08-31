# PIM GEMV 软件栈与地址翻译预取实验原型

这是一个面向论文研究的可执行原型，用于把一个 BF16 GEMV 降低为 32×32 的
`PIM_GEMV` 事件，并评估地址翻译预取器。它刻意把以下四件事分开：

1. `AIM_PACKED_V1` 决定权重怎样打包；
2. `PIMPlan` 决定 tile 集合及 AS/OS/BOS 指令顺序；
3. runtime 绑定实际宿主缓冲区地址，并生成可控的体系结构 VA/页表；
4. simulator 只消费可见的 PC、operand VA、TILECFG 和页表，统计预取效果。

当前版本适合先设计和筛选预取器。论文最终的 full-system 结果仍应把相同 trace
schema 接入 gem5，并加入普通 CPU memory references、STLB/PTW 竞争和 shootdown。

## 已实现的语义

- BF16 权重和 activation，FP32 partial sum，BF16 最终写回；
- 固定 32×32 tile，`valid_rows/valid_cols` 只表示 K/M 尾块；
- 单一 `PIM_GEMV` 加 `first_k/last_k`，不需要三条独立 opcode；
- `matrix_va` 只能指向 `AIM_PACKED_V1`，不能直接指向普通 row-major 权重；
- activation-stationary、output-stationary、bounded output-stationary；
- 同一个 PIMPlan 驱动 reference execution 和 trace backend；
- trace 同时记录实际 NumPy `host_va` 和用于受控页面实验的 `va`；
- 4KB、2MB、1GB 和 mixed 页表；
- demand-only、next-page、stride、PIM-window 四种翻译策略；
- stall、TLB hit、prefetch accuracy/coverage/timeliness/unused 等指标。

## 目录

```text
pimstack/model.py       ISA、shape、schedule 和硬件配置
pimstack/packing.py     AIM_PACKED_V1 persistent weight packing
pimstack/plan.py        GEMV -> 32×32 PIM_GEMV lowering
pimstack/runtime.py     实际缓冲区、VA 绑定、FP32 reference backend
pimstack/vm.py          4K/2M/1G/mixed 页表回放
pimstack/trace.py       JSONL trace schema
pimstack/prefetch.py    可插拔预取器接口与基线
pimstack/simulator.py   TLB、page walk 和预取时序模型
examples/               自定义预取器示例
tests/                  数值、尾块、页面和预取回归测试
```

## 直接运行

本工作区可用的 Python 为：

```powershell
$PY = 'C:\Users\feiya\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
```

先生成一个带数值校验的小 trace：

```powershell
& $PY -m pimstack generate `
  --m 96 --k 160 --schedule bos --bos-group 4 `
  --page-policy 4k --address-mode replay --check `
  --output artifacts/demo_4k.jsonl
```

比较四种预取策略：

```powershell
& $PY -m pimstack simulate artifacts/demo_4k.jsonl `
  --prefetchers demand,next-page,stride,pim-window `
  --distance 8 --tlb-entries 64 --walk-latency 120 --issue-gap 8 `
  --metrics artifacts/demo_4k.metrics.json
```

生成 LLM FFN up/gate 常见的 `M=11008, K=4096` trace 时，不必生成随机权重：

```powershell
& $PY -m pimstack generate `
  --m 11008 --k 4096 --schedule bos --bos-group 4 `
  --page-policy mixed --address-mode replay `
  --output artifacts/ffn_up_mixed.jsonl
```

这会分配真实的 packed weight/vector/result 缓冲区，但不做昂贵的数值计算。

## host VA 与 replay VA 为什么同时存在

`host_va` 是本次 Python 进程真实分配得到的指针，用来证明 buffer 生命周期、大小和
tile offset 不是公式伪造的。普通用户进程无法可靠申请 1GB huge page，也无法保证
NumPy 指针按 1GB 对齐。因此受控页面实验使用 `va`：runtime loader 保留真实的
allocation size 和 tile offsets，只把整个 allocation 重定位到适合 4K/2M/1G 的
虚拟区域。预取器只看到 `va`，不会看到 `host_va`。

如果要直接使用实际进程地址，使用：

```powershell
--page-policy 4k --address-mode host
```

非 4KB policy 必须使用 `replay`，避免生成架构上不可能的未对齐 huge-page 映射。

## Trace 中一条 PIM_OP

```json
{
  "event": "PIM_OP",
  "pc": 4206592,
  "phase": "FIRST",
  "matrix_va": 17592186044416,
  "vector_va": 17592192335872,
  "result_va": 17592192344064,
  "valid_rows": 32,
  "valid_cols": 32,
  "footprints": [
    {"operand": "matrix", "access": "R", "length": 2048, "required_now": true},
    {"operand": "vector", "access": "R", "length": 64, "required_now": true},
    {"operand": "result", "access": "W", "length": 64, "required_now": false}
  ]
}
```

`mb/kb` 会被写入 trace 供离线归类，但自定义硬件预取器不应使用它们。硬件策略只能
使用 PC、ASID、operand VA、访问权限、TILECFG 和正常的历史状态。

## 写自己的预取器

继承 `TranslationPrefetcher`：

```python
class MyPrefetcher(TranslationPrefetcher):
    name = "my-prefetcher"

    def on_decode(self, index, operations, api):
        # 选择一个未来已进入 decode/prepare window 的 PIM instruction
        target = index + 4
        if target < len(operations):
            for fp in operations[target]["footprints"]:
                api.prefetch_interval(fp["va"], fp["length"])

    def on_demand(self, context, api):
        # 可选：根据 PC/operand 的历史 translation stream 学习
        pass
```

完整可运行示例见 `examples/custom_prefetcher.py`。

## 运行测试

```powershell
& $PY -m unittest discover -s tests -v
```

## 当前实验边界

- 该原型模拟 translation readiness，不模拟 DDR5 command timing；
- page walks 当前使用固定 latency，尚未限制 walker 数量和 walk-cache；
- PIM event 已完整，普通 CPU memory trace 的采集/合并接口留给 gem5/Pin 后端；
- mixed policy 默认：大权重优先 1GB/2MB，vector/result 用 4KB；
- layout 与 schedule 的选择不读取 TLB miss、page size 或 predictor 状态。

这些边界是有意保留的：先验证地址翻译预取器的机制，再逐步加入 PTW 资源竞争，避免
一开始把软件、DDR5 时序和预取器混在一起而无法定位收益来源。
