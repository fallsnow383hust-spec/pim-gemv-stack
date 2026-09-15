# PTW pending queue 修改与验证记录

状态：**最终补丁已同步服务器并通过 MMU、Python、ChampSim O3/PIM 自测与实际 trace smoke test。**

## 模型边界

一条 PIM 架构指令仍只占一个 ROB/PIM 内存操作项。其子地址经共享 DTLB/STLB 访问；本补丁只修改 STLB miss 后的 page-walk 资源层次，没有引入架构可见的 batch translation queue。

```text
STLB miss
  → STLB MSHR tracking（同 4KB VPN 合并仍按原模型）
  → PTWQueueWait（队列满时等待入队）
  → 有限 PTW pending queue（待分配 walker）
  → active walker（PSC/PTE cache/DRAM/fill）
```

默认模型参数：`ptw_queue_entries=4`、`walkers=4`、`walk_ports=1`。`ptw_queue_entries` 是论文建模参数，不是从服务器自动读取的处理器属性。STLB MSHR 从 miss allocation 到响应完成一直占用，因此默认 `stlb_mshrs=4` 仍限制未完成 STLB miss 的总数；独立队列不意味着无界积压。若要测队列容量敏感性，应联合扫描 STLB MSHR 和 walker 数量。

## 新增可解释性指标

- `ptw_admission_wait_*`：STLB miss 获得 tracking 项之后、进入 PTW pending queue 之前的等待。
- `peak_ptw_queue`、`ptw_queue_full_cycles`：有限待启动队列的占用与反压。
- `ptw_queue_wait_*`：已入队到实际 page walk 启动的等待；包含平均、P50、P95、最大值。
- `peak_walkers`、`walker_busy_cycles`、`walker_saturated_cycles`、`walker_blocked_cycles`：active walker 的资源状态。
- `walk_service_*`：page walk 启动到最终翻译 fill/响应的服务时间；包含 PSC 与 PTE cache/DRAM 等待，并非纯页表访问延迟。
- 原有 `l1_mshr_full_cycles`、`stlb_mshr_full_cycles`、`pte_memory_full_cycles` 一并输出，便于区分 miss 数量与资源堵塞。

`ptw_queue_full_cycles` 只在队列已满且至少有一个 miss 正等待入队时增加；`walker_blocked_cycles` 只在 walker 全忙且有已入队 miss 等待启动时增加。`walker_saturated_cycles` 记录全忙周期，不等于阻塞周期。同一周期 walker 启动释放队列项时，允许一个等待 miss 复用该项，避免额外的满队列空泡。

## 验证证据

在服务器 `xfy@100.101.227.27` 的 `codex/stage4-ptw-queue` 分支上完成：

- MMU CMake 编译成功，`ctest` 的 `isolated_mmu` 和 `champsim_clock_adapter` 均通过。
- 定向测试覆盖 PTW pending queue 容量、queue-full 反压、enqueue-to-launch 等待、walker 服务时间、每周期最多一个 walk 启动及资源排空。
- `tests.test_mmu_stage2` 的 4 项 Python 配置/trace 测试通过。
- ChampSim O3/PIM 集成目标 `pim_ooo` 编译成功，`actual_ooo_pim_contracts` 自测通过。
- 最终版本的 `ptw_admission_wait_*` 与“同周期出队后入队”修正已重新完成上述全部测试。
- 使用 `m37_k65_r1_4k`、无翻译预取的小 trace 运行 O3/PIM smoke test，24 条指令全部退休，144 个翻译请求全部返回，5 次 walk 的队列与服务统计守恒。

smoke test 关键结果：

```json
{
  "demand_l1_misses": 32,
  "l1_mshr_full_cycles": 467,
  "walks": 5,
  "ptw_queue_enqueues": 5,
  "peak_ptw_queue": 0,
  "ptw_queue_full_cycles": 0,
  "ptw_admission_wait_cycles_sum": 0,
  "ptw_queue_wait_cycles_sum": 0,
  "peak_walkers": 4,
  "walker_saturated_cycles": 463,
  "walker_blocked_cycles": 0,
  "walk_service_cycles_avg": 377.8,
  "walk_service_cycles_p95": 474
}
```

`peak_ptw_queue=0` 不是漏统计：该配置的 STLB MSHR 与 active walker 都是 4，进入 pending queue 的请求在同周期立即获得空闲 walker，所以没有跨周期驻留；定向测试将 walker 限为 1、queue 限为 2，已经验证 queue 达到 2、出现 full-cycle 和非零等待。这个结果也说明主配置当前更早受到 L1 MSHR 限制，而不是 PTW pending queue 堵塞。

## 论文使用限制

旧 Stage 3/3.5/4 执行时间与预取对比使用了 PIM 子地址逐 VA、跨指令轮转注入模型；这个模型已经被确认与目标 ISA 内部访问语义不符，旧性能数字不得作为正式论文结论。后续分支已将提交宽度与共享 DTLB 查询宽度合并，并按多地址 PIM 指令连续注入；修正后的 Stage 3.5/4 结果保存在带 `multi-address` 后缀的新目录中，不覆盖本报告的 PTW Queue 历史证据。
