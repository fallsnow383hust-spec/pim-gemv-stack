# Qwen2.5-32B 全部 64 层连续 decode 采集与 ChampSim 回放

2026 年 11 月 17 日 15:49:34（北京时间），pim-server 启动真实 Qwen2.5-32B-Instruct BF16 的无筛层 Pin 采集。16:06:22 的现场检查确认 CPU 2 上运行的进程同时映射了模型、stage513-decode、Pin 和 v12 采集器。当时仍处于 decode ROI 前的 55-token prefill，已耗 CPU 1,006.59 秒，压缩流 0 字节。两条计时服务于 15:59:48 进入等待完整输入状态，完整模型的正式结果为 0/6。[现场回执](../../reports/pim-qwen32b-full-decode-20261117/launch-checkpoint.json)

## 为什么需要再采集

原采集执行了两个完整 decode token，共 1,064,455,466 条架构指令。旧策略只写出预定义窗口及其预热和边界，总计 223,761,347 条记录。在第 2 个 token 中，真正进入性能统计的是入口、第 1、11、32、53、64 层和输出头，共 51,405,350 条指令。其余层的 GEMV 标记和全局页清单可以确定位置与规模；连续回放还需要缺失区间的指令顺序、寄存器依赖、取指 PC 和访存地址。前批先使用已有输入取得逐窗配对结果。本次用同一版本采集器将 `-sample_layers` 从 64 改为 0，写出两个 token 的每条记录。[之前的采集验收](../../reports/qwen32b-timing-input-v4/REPORT.md) · [采样范围和权重](../../reports/pim-four-compute-full64-20261116/strata-contract.json)

## 本次计时范围

| 项目 | 配置 |
|---|---|
| 模型 | Qwen2.5-32B-Instruct，修订 `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，64 层，BF16 权重、F32 KV、上下文容量 256。55-token prompt，固定两个 decode 输入 |
| 主要测量 | 第一个完整 decode token 预热，连续测量第二个完整 decode token。从入口经过全部 64 层直到 LM head 和 token 末尾。每层 7 次 GEMV，加输出头共 449 次，合同要求 31,234,560 条 PIM 指令。CPU、注意力和 KV 指令纳入同一窗口 |
| 预热敏感性 | 同一个第二 token 另做两对，分别从前一个 token 倒数 1、4 层的 Q 投影开始预热，持续到测量边界。各对使用自己的完整基线 |
| 共同配置 | 四级页表、4 KiB 页，共享 STLB/PTW，ITLB MSHR 4，pending queue 4，walker 4，walk 发起 1/cycle。4 组 PIM 计算，每组 1 个位置，2 条返回通路。CPU 取指、CPU 数据和 PIM 操作数均走原翻译路径 |
| 对照 | 基线 DTLB/STLB MSHR 8/16。组合 Oracle 1088/1088，对所有符合最深 PWC 命中条件的 walk，在末级 PTE 读被内存层级接受或合并后释放通用 walker。仍完成末级读取，并验证两种大容量 MSHR 均无满载阻塞周期 |

每项从本次 marker 取得起止序号，从本次 inventory 重建数据映射和取指页。采集接收端在写压缩流时计算 SHA-256。回放逐条核对序号、CPU 索引、PC、访存、PIM tile/操作数和依赖，验收完成指令数、数据/翻译收发守恒、队列排空、物理布局与流水线配置。只有同一预热档基线和 Oracle 的提交字节摘要、工作量和映射均一致后才发布周期比。预填充用于建立真实 KV 状态，本批性能范围是一个 decode token。这一范围不覆盖长上下文和多 token 生成吞吐。[模型与窗口合同](../../configs/qwen32b_full64_trace.json) · [配对执行和验收代码](../../experiments/pim-four-compute-full64-20261116/full64_replay.py)

## 输入、执行资源和功能验证

- 复用已验收 GGUF 的设备、inode、文件大小、修改时间及既有版本记录。此前验收的模型 SHA-256 为 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`。本次独立核验 Pin、采集器、执行文件、prompt 及 teacher 文件的小文件摘要。模拟器 SHA-256 为 `a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85`，流水线为 `a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3`，基线 MMU 为 `e735ed60986786bd5f84ac43433960ed7fd2dcda777df72f96891ce604f164a0`，组合 Oracle MMU 为 `16dc6aac95d19d5791714b71db1f5daf0a393da5175355e99ae5bdb8a527197d`。[采集参数与工具版本](../../reports/pim-four-compute-full64-20261116/capture-plan.json)
- 服务器持久盘启动前约余 14.37 GiB，完整流以 zstd 压缩存入本批私有 tmpfs。每个工作单元内存上限 20 GiB，任务 swap 禁用，保留 16 GiB 主机可用内存。两条计时通道各需观察到 33 GiB 可用内存后才开始构建大布局，起步阶段错开。模拟器绑定物理核 6、8，各自的流读取进程绑定 10、12。全量采集器绑定 2，压缩器绑定 4。[采集执行脚本](../../experiments/pim-four-compute-full64-20261116/full64_capture.py)
- 修正全量 stdin 回放头，加入新采集的 `instruction_pages`，同时核验真实 routing 文件。16 项本地配置与归一化回归通过。16:03 在服务器上的 16,384 条指令门槛测试通过（512 条预热、15,872 条测量）。基线文件/流式两种输入的整个统计对象完全一致，均为 33,493 周期；组合 Oracle 文件/流式的统计对象亦一致，均为 31,691 周期。这里只验收通路，正式加速比取自全层测量。[原始小测试回执](../../reports/pim-qwen32b-full-decode-20261117/stream-validation.json)
- 全层输入须经 898 组完整 GEMV 边界、指令总数、迁核与截断检查。小型回执、输入元数据和模拟器输出由本机有限任务轮询取回。回收端校验输出 SHA-256、原始日志尾部统计和配对比值。[回收与本地复验代码](../../experiments/pim-four-compute-full64-20261116/collect_full64.py)

## 前一批的收尾和比较边界

14:02:14，旧分层基线最后一个输出头窗口完成，四层预热、测量 10,462,237 条指令（760,320 条 PIM）、30,274,171 周期。重新核对了 14 份原始输出及对应输入摘要。一层和四层预热的加权 token 基线分别为 1,214,811,427 和 1,215,792,680 周期，后者高 0.08077%。旧组合 Oracle 的 1.06206× 供分层估计与后续全层结果对照。全层正式加速比需要新基线和同档 Oracle 的实际周期。[分层最终汇总](../../reports/pim-qwen32b-full-decode-20261117/previous-sampling-final.json) · [最后一窗原始记录](../../reports/pim-four-compute-full64-20261116/strata/head_tail-warm4) · [旧 Oracle 结果](2026-11-17-pim-four-compute-oracle-results.md)
