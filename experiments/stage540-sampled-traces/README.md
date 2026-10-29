# Stage540：真实 CPU/PIM 混合 trace 的连续窗口采样

目标是把捕获的 PIM 新指令送入已有 ChampSim PIM 扩展，获得时序、TLB、PTW 和预取指标。第一轮用可核对的 1.7B/7B 捕获检验采样链路；它不是 32B/72B/405B 的真实推理结果，也没有完成代表性采样校准。

## 已有实现核查

- ChampSim：复用 Stage537 隔离构建的 `pim_ooo`，SHA256 `97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739`。包括 PIM 指令/依赖、完整页面翻译、同页复用、walk 合并、有限计算组、128B 返回及 CPU 合并。此次不改模拟器二进制。
- Virtuoso：另一聊天《TRAIL_MICRO26》2026-10-18 的 PIM 讨论明确以“当前已做的是可行性核验，代码尚未修改”结束。当前 `Virtuoso-cpu-prefetch` 的 CPU/TLB 预取和 CPU Oracle 扩展不等于 PIM ISA 适配。不能把其中的 ROI hook 名称 `pim_trace_*` 当作 PIM 执行支持。
- 本轮未改动 Virtuoso 或其正在运行的 CPU 实验。研究路线继续是 PIM 混合指令；先使用已可运行的 ChampSim 后端，不要求用户在 PIM 与 CPU 研究之间重新选择。

## 文件与数据流

| 脚本 | 作用 |
|---|---|
| `sample_native_stream.py` / `collect_local.py` | 只读扫描服务器保留的 native CPU/PIM trace，将预先指定的连续窗口压缩传到 Windows |
| `validate_samples.py` | 检查输出 SHA、gzip CRC/EOF、窗口序号、CPU 指令索引、精确字节范围、PIM 几何/slot/依赖和 sidecar |
| `inventory_native_stream.py` / `collect_inventory.py` | 对 7B 全捕获建立 CPU/PC 与所有 PIM 矩阵/向量/结果范围的合并页区间；不生成模拟性能 |
| `normalize_samples.py` | 一条捕获指令对应一条 mixed-v12 指令，保留 PC/VA/访存宽度，按既有规则重编号寄存器 |
| `replay_memfd.py` / `run_sample.py` | 单实例、有限时间，用 Linux 匿名内存文件向冻结二进制提供输入和接收结果；新文件只保存到 Windows |
| `validate_replays.py` | 独立检查退休指令、PIM、翻译/data 守恒、返回字节、资源和配对布局；计算窗口指标 |
| `test_sampling.py` | 跨页/tail、寄存器依赖、布局错误、地址重定位、溢出和 Oracle/预取配置隔离测试 |

原始采样与规范化 trace 位于 `reports/stage540-sampled-traces/runs/`、`normalized/`，仅保存在本地，被局部 `.gitignore` 排除。Git 保存代码、小型元数据、配置、原始计数与哈希，不保存模型或 trace。

## 固定的首轮输入

1.7B 来自完整 24 层、7B 来自完整 28 层、BF16、F32 KV、context256、单应用线程的旧 1+1 decode 捕获。没有重新执行模型或下载权重。捕获中的 PIM 操作是原先明确规定的逐指令替换，不是完整原生 x86 GEMV；本轮不提供独立数值推理认证。

每模型从第二个 token 选择前部 Q、中部 Q、最后一层 Q、lm_head 四个锚点。每个窗口保留连续 1,000,000 条前置指令、250,000 条测量指令，以及 1 条分支前瞻。窗口中的 CPU/attention/KV 流量按原记录保留；这四处锚点尚不是覆盖所有阶段的统计样本。没有权重，没有整 token 的时间估计。

所有指令保留原绝对 `seq`，仅模拟器要求的 `event_seq` 从零开始。特殊寄存器 rsp/rflags/rip 映射为 6/25/26。CPU 地址寄存器与数据源去重后，联合依赖集合不变。CPU `memory_accesses` 的字节宽度、方向、分段掩码信息不作统一宽度替代。

八个窗口的最后一条测量指令均不是 taken branch，因此前瞻记录可以只用于边界校验，不送入退休计数。所有内部 taken branch 的下一条 PC 保留。若未来窗口以 taken branch 结束，规范化器会拒绝；需要显式有界 reader 支持，不能静默丢失分支目标或冒用 decode token 元数据。

## 地址空间和历史状态是两件事

1.7B 保留完整 trace 的 VM_MAP、原寄存器映射及原 layout manifest，共 861,008 个 4KiB 页面；其布局 SHA 必须与 Stage539 一致。7B 对全部 259,831,602 条原指令扫描 CPU 访存及 PC，并合并 394 次 GEMV 调用的完整范围，共 3,460,895 页。每个 7B 窗口使用同一全局清单和固定分配策略，各对照必须产生相同布局 SHA。没有把不同矩阵重定位到同一小块 VA。

但“映射完整”不等于“微架构历史完整”。本轮只详细执行每窗前 100 万条指令来预热，不能声称已经恢复了完整程序执行到该处的 TLB、PWC、PTE cache、预测器和队列状态。入口以前的寄存器生产者作为 live-in，不模拟数值；统计中单独保留未观察到生产者的诊断数。窗口前后采用既有 drain 规则，对所有方案一致，但可能产生边界误差。

正式推断前，还需要：相同测量窗口的多种预热长度、与完整前缀执行的误差对照、更多 FFN/attention/层间阶段，以及预先冻结的采样权重。加权总体 CPI 时应加权周期和指令数，不能简单平均每窗 IPC 或加速比。相关方法参考 [SimPoint FAQ](https://cseweb.ucsd.edu/~calder/simpoint/sim-points-FAQ.htm)。

## 时序对照与资源

首轮只给每模型 `front_q` 窗口建立 baseline、PIM L1 Oracle、PIM STLB Oracle、既有 `pc_role_stride` 四项同输入配对。Oracle 保留正常查找统计，只改变 PIM 翻译结果；CPU 普通翻译不做 Oracle。预取器使用原实现的 PC/role 训练口径，distance=1，其余硬件固定。这个预取器不是 TRAIL，也没有宣称新算法。

新服务器持久文件为 0 字节；输入、配置、输出、日志使用 `memfd`，结果传回 Windows。每次仅一个回放进程，CPU6，地址空间 12GiB，任务 RSS <8GiB，MemAvailable >=32GiB，进程 swap=0，回放最多 180 秒。只读清单扫描另限 CPU2、地址空间 1GiB、RSS <512MiB、1800 秒。既有 Stage539 磁盘保护阈值没有修改；该阶段已结束，本轮避免磁盘落盘，不重启其控制器。

不要直接重跑已存在目录。运行一个尚未完成的同定义 case 时，指定新的独立输出目录，先核实当前进程与检查点。例如：

```powershell
python -B experiments/stage540-sampled-traces/run_sample.py `
  --normalized reports/stage540-sampled-traces/normalized/smollm17-v1 `
  --sample front_q --case baseline --cpu 6 `
  --out reports/stage540-sampled-traces/runs/NEW-INDEPENDENT-CASE
```

不能把四个窗口或前部窗口的速度直接当全模型速度，也不能拿 Stage539 全 token baseline 计算本轮加速。超大模型的真实 trace 获取、代表性校准及 Virtuoso PIM 适配仍是后续工作。
