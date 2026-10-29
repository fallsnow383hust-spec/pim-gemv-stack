# LATPC 负载选择与科学计算 full_pages 对照

2026-10-29，侧对话独立任务。用户将参考论文更正为 LATPC，并明确选择：PIM 模拟，按新完整页面翻译模型跑 baseline／Oracle／预取器。

## 论文依据与范围

LATPC: Accelerating GPU Address Translation Using Locality-Aware TLB Prefetching and MSHR Compression，MICRO 2025，DOI 10.1145/3725843.3756069。本地原文第 9 页、印刷页 426 的表 3：ATAX / BiCG / GESUMMV / MVT 属于 Regular+High，L2 TLB MPKI 分别为 78.46 / 78.52 / 79.20 / 40.00；Footprint 分别 8.04 / 8.04 / 6.14 / 9.03 MB。原文主实验为 Accel-Sim 上 RTX2060-like GPU、4KiB 页面。其指令口径、线程映射、TLB 层次和代码不同，不能把这些数值当作 PIM 目标或直接与 Xeon MPKI 相除。

本轮选择三类已有且经过数值验收的 PolyBench-inspired 内核，共四种尺寸；MVT 是可扩展候选，尚无验收过的本项目驱动，本轮不伪称已运行。BEM/GMRES 是我们此前额外的应用负载，不来自 LATPC 表 3。没有实现 LATPC 硬件，本轮预取器仍为已有 pc_role_stride。

| 负载 | 计算 | BF16 矩阵存储 | 本轮窗口 |
|---|---|---:|---|
| ATAX 2048×3072 | t=Ax；y=Aᵀt | 24MiB，含转置 | 8次真实预热＋32次真实测量 |
| BiCG 2048×3072 | q=Ap；s=Aᵀr | 24MiB，含转置 | 同上 |
| GESUMMV 2048² | y=1.5Ax+1.2Bx | 16MiB | 同上 |
| GESUMMV 4096² | 同上 | 64MiB | 同上 |

ATAX 保留中间向量 BF16 转换，BiCG 是双 matvec 内核而非完整迭代求解器，GESUMMV 保留 CPU 合并。转置预处理在捕获 ROI 之外，其成本与双份矩阵占用必须披露。科学迭代不是 decode token；不声称稳态或原版 PolyBench 分数。

## 固定实验定义

- 输入：服务器 scientific-stage517-v3 下四负载的 pilot / capture，旧 trace 只读。短窗口 1＋1 仅用于四项入口验收；全部通过才进入 16 项完整对照。
- 每负载四项：baseline、PIM L1 Oracle、PIM STLB Oracle、pc_role_stride distance=1。每次完整回放同一 trace，不截取 128 个输出，不新采模型或大 trace。
- 使用冻结 Stage537 release 二进制，SHA256 `97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739`；MMU 配置 SHA256 `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`，与当前 LLM 路线同硬件定义。
- full_pages：覆盖完整操作数页面、指令内同页复用、真实 TLB/walk 排队。保持2执行组、96周期计算、128B返回、CPU累加合并。PIM 数据与 PTE 共享争用仍被抽象。
- 每负载 baseline 生成独立 ChampSim 物理布局，其余三项读取该布局。旧科学实验的 fixed-latency/expanded baseline 和旧 LLM baseline 不用于新收益。
- 核验捕获通过、精确 CPU 访存宽度、GEMV 边界、四十次迭代与完整指令数。由每次两个 GEMV 的几何独立推导 PIM 数，不能只相信回放输出。
- 验收退休指令、CPU/PIM 数、请求响应守恒、计算/返回字节守恒、页面数量/布局一致、自然标签 miss 与有效 miss 分开、Oracle独立PIM walk归零、预取结果守恒。每个已完成case导出小文件后本地再算一次。

## 并行与资源

独立服务器RAM目录 `/dev/shm/pim-latpc-science-20261029-v1`，CPU4单回放串行队列。现场核对CPU4/32同核，避开主任务CPU2/6及其SMT伙伴30/34，也不操作Virtuoso进程。原 trace 不复制、不重新hash；复用捕获SHA证据并记录前后size/mtime/inode/device。小源码、配置、结果重新hash。

本任务RSS＋RAM文件<2GiB；与Stage541合计<8GiB；系统MemAvailable≥32GiB；进程swap=0；每进程地址空间4GiB；RAM文件<128MiB；不新增服务器持久磁盘文件，不下调旧磁盘预留线。短gate15分钟，完整case2小时，有限队列最多36小时。触线或任何验收失败只停止本任务子进程，保留证据，不盲目重跑；控制器退出身份须现场核对。

这是一个有限的实验执行队列，不新建侧对话定时监测。最终证据收集由 manage.py collect 执行；state/CHECKPOINT 区分待启动、正在运行和通过，不能将排队称为完成。

## 指标与结论

MPKI分母为同一次科学ROI全部退休架构指令；另保留原始miss和PIM指令数。speedup=C_baseline/C_case；周期减少=1−C_case/C_baseline；IPC=N/C；固定N时IPC比等于周期加速比。独立walk平均延迟=sum(walk_cycles)/completed_walks，合并等待另外计数。

这组对照回答：在真实循环/依赖和完整页面翻译下，规则稠密科学内核是否也暴露PIM翻译瓶颈，L1/STLB理想上限多大，已有预取器能兑现多少。它不直接复现LATPC性能，也不把Xeon大页收益当作PIM Oracle。
