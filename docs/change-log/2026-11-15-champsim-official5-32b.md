# 2026-11-15　参照 ChampSim 官方单核示例的五级 32B 实验

用户选择使用官方示例的五级页表和可映射的 MMU 参数，在项目的 PIM GEMV 模拟器上运行新的基线与邻域合并对照。输入仍为 Qwen2.5-32B `layer-001/warm1`，页大小 4 KiB，预热 19,027,196 条，测量 8,094,371 条，其中有 476,160 条 PIM 指令。两项的 PIM、CPU 流水线、数据缓存、DRAM、页布局策略和取指路径相同，唯一的干预开关为 `neighborhood.enabled`。现有项目默认配置仍指向四级组。[本次五级配置](../../configs/champsim_mmu_5level_itlb_official_reference.cfg) · [四级正式结果](2026-11-15-champsim-itlb-32b-complete.md)

## 参数如何映射

来源为官方提交 `cc508a563345eeceece3b3f8a36449ece3b83878` 的 `champsim_config.json`，SHA256 为 `34ecaffaf022890b850729c606bca1d909cc09d70d51a7dead92bfe8fb741217`。用五级二进制的同一组 MMU 目标文件链接参数探针，检查实际解析后的值。[官方单核示例](https://github.com/ChampSim/ChampSim/blob/cc508a563345eeceece3b3f8a36449ece3b83878/champsim_config.json) · [实际配置与小样本结果](../../reports/champsim-official5-32b-20261115/gates.json)

| 结构 | 本批五级设置 | 对应关系 |
|---|---|---|
| ITLB / DTLB | 各 16 组 × 4 路、8 项 MSHR、1 周期、每周期查 2 项 | 对齐组数、路数、MSHR、延迟和 tag 带宽 |
| 共享 STLB | 128 组 × 12 路、16 项 MSHR、8 周期、每周期查 1 项 | 同上 |
| PSCL5 / 4 / 3 / 2 | 依次 1×2、1×4、2×4、4×8，单位为组×路 | 对齐四级中间页表位置缓存的几何参数 |
| PTW 入口 | pending 队列 16 项，每周期最多启动 2 个 walk | 分别参照 `rq_size=16` 与 `max_read=2`。项目状态机每周期最多新入队一项 |
| 项目内的 walker / 在途 PTE 行事务 | 4 / 4 项，PTE 发出与共享翻译回填各 1/cycle | 沿用项目执行资源。这些资源在官方 PTW 中没有逐项等价的硬上限 |

官方示例填写 `PTW.mshr_size=5`。固定提交的构造函数保存这个值，`operate()` 接纳新请求时检查接收带宽和下游队列，没有按 5 限制在途条目。官方 `max_write=2` 用于 PTW 的完成与继续遍历，项目有不同的回填、PTE 发出及中间状态。TLB 各自的 RQ/WQ 和独立填充端口、PSCL 的查询时序也按项目模型执行。本批的比较对象为采用官方可映射参数的项目 PIM 系统。[官方配置生成](https://github.com/ChampSim/ChampSim/blob/cc508a563345eeceece3b3f8a36449ece3b83878/config/instantiation_file.py) · [官方 PTW 接纳与回填](https://github.com/ChampSim/ChampSim/blob/cc508a563345eeceece3b3f8a36449ece3b83878/src/ptw.cc) · [本项目 MMU](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc)

## 编译、验收与正式运行

在冻结的 `6f0e3d256647f2826bb9b436e513988ebf8f5ae2` 模拟器源码上，以 `PIM_PAGE_TABLE_LEVELS=5` 编译所有目标文件，构建入口默认值仍为 4。五级二进制 SHA256 为 `08e80ddbc49f26333c2c10488e2f1aea1004f2e068961a8adb60603bf4edea22`，配置为 `36afb263d004b85dcf9b047c81995ba0cdc0c6636e84ac3adfbf9404bc7d24d9`，正式输入为 `b37d9ce9a0dcc418a977dbf198bee738eb6164fa8aec98f52b443c24f490d8aa`。[编译入口](../../experiments/champsim-itlb-4level-20261113/build.py) · [验收程序](../../experiments/champsim-official5-32b-20261115/qualify.py)

服务器部署将 `prepare.py`、`formal.py`、`snapshot.py`、`qualify.py`、`profile_probe.cc`、`frontend_gate.py`、该 MMU cfg 与固定提交的 `champsim_config.json` 放入同一运行目录。单独的 `build/` 由 `build.py --page-table-levels 5` 生成。通过 `qualify.py` 取得 `build-result.json` 后，由限资源的 systemd 用户服务执行 `formal.py --official-five`。[正式运行入口](../../experiments/champsim-itlb-32b-20261115/formal.py) · [参数探针](../../experiments/champsim-official5-32b-20261115/profile_probe.cc)

前端微测试核实冷数据翻译读取五个 PTE，开启取指后同页数据可命中共享 STLB。PIM 算例翻译两个矩阵页、一个向量页，主机操作数读取为零。两项真实 trace 小样本各退休 16,384 条指令，取指翻译请求分别为 3,297 和 3,298，均全部返回。两项布局哈希相同，关闭/开启的邻域更新为 0/342。[小样本、构建及启动回执](../../reports/champsim-official5-32b-20261115/server-startup.json)

服务器在前一组于 14:25:20 收尾后运行本批。五级正式基线于 14:44:52 启动，开启版排在其后。两项分别要求启动时主机可用内存 ≥50 GiB、磁盘 ≥33 GiB，运行中各保留 ≥32 GiB，单 CPU、零 swap。主机物理内存 61.30 GiB，四级两项的实测 RSS 峰值为 15.08/15.26 GiB。基线启动时主机可用内存 50.06 GiB，磁盘 33.08 GiB。14:46:15/19 两次采样均核实模拟器、启动标识与 cgroup，CPU ticks 从 8,379 增至 8,680，swap 为 0。运行目录为 `~/projects/pim-gemv-stack-stage512-20260927/itlb32b-official5-20261115-v1`。[正式现场采样](../../reports/champsim-official5-32b-20261115/launch-check.json)

为达到磁盘启动线，将早前已逐项备份且当前闲置的 123 个 gem5 编译缓存，共 423,099,968 字节，放回其既有内存盘路径，磁盘原路径通过链接继续可用。操作前重新验证持久归档及其 314 个成员的 SHA256，操作时仅选择与既有恢复记录一致的对象并逐文件校验。重启后可按清单从已有归档恢复。[本次缓存清单](../../reports/champsim-official5-32b-20261115/cache-space.json) · [历史归档清单与哈希](../../reports/neighborhood-speedup-20261111/cache-recovery-r1/cache-offload-plan.json)

正式加速比须在同一五级布局下，用两个已验收的测量周期相除。当前四级与五级同时改变了页表深度、TLB 几何结构、端口和 PTW 入口，跨组周期差包含这些因素的共同影响。

## 15:32 正式配对完成

两项均以退出码 0 结束。独立核对了原始输出 SHA256、模拟器标准输出末行、实际 MMU 资源、排空、退休指令和布局。两项均测量 8,094,371 条指令，其中有 476,160 条 PIM 指令。布局 SHA256 为 `05173a18fb251798240485d7b8a01512fae5c7d97efe9cdd6e8e6fc4bc3dbb76`，映射清单 SHA256 为 `39e82b5ce5bc20d56f0864bbbf4963d785712dc6d1a7c02f1a2ade1789d8be30`。[独立验收与输出哈希](../../reports/champsim-official5-32b-20261115/completed-pair.json)

| 五级正式测量 | 程序周期 | 启动的 walk | 逻辑 PTE 读 | PTE 行事务 | DRAM 读 | 邻域更新 |
|---|---:|---:|---:|---:|---:|---:|
| 基线 | 29,554,644 | 244,720 | 245,704 | 166,588 | 68,701 | 0 |
| 开启邻域合并 | 28,888,743 | 162,328 | 162,867 | 162,860 | 68,701 | 84,300 |

在同一五级配置内，邻域合并节省 **665,901 个程序周期**，周期下降 **2.2531%**，加速比 **1.023051×**。逻辑 PTE 读减少 82,837 次，PTE 行事务减少 3,728 次，两项的 DRAM 读数相同。此对照只改变邻域合并开关。末级 PTE 等待释放在单独的四级批次中验证。[基线原始输出](../../reports/champsim-official5-32b-20261115/baseline-output.json) · [邻域原始输出](../../reports/champsim-official5-32b-20261115/neighborhood-output.json)
