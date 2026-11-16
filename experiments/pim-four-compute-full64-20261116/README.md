# 四路 PIM 计算与完整 64 层回放

用户要求让循环内四条独立 PIM 指令具备重叠计算的资源，并扩大测量覆盖。当前入口使用 configs/champsim_pipeline_4level_itlb_4compute.json，DTLB/STLB MSHR 为 8/16，ITLB 为 4，页表四级。CPU 取指和数据按正常翻译路径执行。

四个物理计算组各有一个计算位置，单条延迟和组内启动间隔均为 96 周期。两条返回通道各按 128 B/10 周期工作。每组等待队列由 16 调为 8、结果缓冲由 2 调为 1，因此全局等待队列总量仍为 32、结果缓冲总量为 4。独立在途上限为 64。四路计算能力是本次明确选择的研究配置，其硬件时间参数仍需后续目标硬件校准。

固定组归属为 `channel * 2 + bankgroup % 2`。四个不同 PC 提供独立累加链，实际可重叠数仍由地址分配和资源就绪决定。相同组的请求保留串行竞争。计数 `bounded_backend.whole_run_peaks.computing` 只统计已开始且尚未结束的真实计算，`measurement_counters.cycles_by_computing` 给出扣除预热快照后的并行数直方图。数据准备和等待结果缓冲的周期分别处理。

现有正常构建入口会自动选择新增 bounded 源码覆盖层。

```sh
python3 experiments/champsim-itlb-4level-20261113/build.py \
  --champsim "$CHAMPSIM_SOURCE" --include "$DEPENDENCY_HEADERS" \
  --build "$BUILD_DIRECTORY" --jobs 1
```

编译后通过普通 `pim_ooo PIPELINE MMU TRACE OUTPUT` 入口加载四路配置。已有首层或双组周期与新配置按各自基线解释。

## 全量输入与测量窗口

configs/qwen32b_full64_trace.json 固定 64 层模型、BF16 权重、FP32 KV、55 个 prompt token、1 个预热和 1 个测量 decode token、context 256、单线程和四组累加器。测量包含第二个 token 的入口、全部 64 层及输出 head，共 449 次 GEMV、31,234,560 条 PIM 指令。首个完整 token 为默认预热，还可在同一测量区间对照前 1 层与前 4 层连续预热。

采集器现有 `-sample_layers 0` 参数输出全量记录。原 `-sample_layers 64` 输入是筛选流，虽包含完整边界和全局页清单，仍缺少连续指令。full_decode.py 的 plan 模式只生成新采集配置和三个回放窗口。

```sh
python3 experiments/pim-four-compute-full64-20261116/full_decode.py plan \
  --markers "$CAPTURE/markers.jsonl" --inventory "$CAPTURE/inventory.json" \
  --workload "$CAPTURE/workload.json" --output full64-plan.json
```

完整新输入准备好后，normalize 模式读取普通 JSONL、gzip 或连续 gzip 分块，检查完整源序号、CPU 指令索引、每个 GEMV 的 tile 顺序、寄存器依赖、所有页面和精确计数，再转换为既有 runner 使用的 v12 格式。输入缺层、被筛选或断流时拒绝产生正式输出，已有输出使用独占创建保护。

```sh
python3 experiments/pim-four-compute-full64-20261116/full_decode.py normalize \
  --markers "$CAPTURE/markers.jsonl" --inventory "$CAPTURE/inventory.json" \
  --workload "$CAPTURE/workload.json" --trace "$CAPTURE/full.jsonl.gz" \
  --warmup token1 --output full64.jsonl.gz --receipt full64-input.json
```

## 验收与状态

9 项 Python 验收通过，覆盖 64 层及三档预热计划、筛选输入拒绝、断流/缺号、依赖和页面保护，以及资源容量。服务器以专属内存盘、单核构建、2 GiB 地址空间和至少 32 GiB 主机可用内存完成 C++ 与 O3 功能验收。四个不同 PC 经正常 O3/MMU 入口，计算峰值为 4，有 93 个周期处于四条同时计算状态。该短测试使用 PIM-only L1 命中隔离计算容量，CPU ITLB 正常执行。相同组竞争、两条返回路径和回填合并排空均通过。

原有 bounded、layout 和完整 self-test 通过，记录见 reports/pim-four-compute-full64-20261116。正式完整 64 层性能结果为 0 项，当前缺少已验收的全量连续 trace。先补采并验收输入，再为四路配置及每档预热建立匹配基线。
