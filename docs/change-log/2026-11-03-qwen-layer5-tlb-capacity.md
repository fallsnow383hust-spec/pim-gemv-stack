# 2026-11-03 · LLM 共享 L1 TLB 与 STLB 容量和回放预算

用户要求测普通 TLB 扩容，并询问一次 LLM 实验所需时间。此前单独扫 L1 MSHR 的工作没有改变 TLB 项数；本轮按冻结的 64/1536 基线，将 L1、STLB 单独或一起设为 2 倍、4 倍。维持原 4/6 路、命中延迟、CPU/PIM 共享、4/4 MSHR、页大小、物理布局、1 个模拟器和原资源限额。关闭预取及 Oracle。[方案](../../reports/qwen-layer5-tlb-capacity/PLAN.md) · [报告](../../reports/qwen-layer5-tlb-capacity/REPORT.md)

输入为已验收的两个 LLM 第 5 层四个短窗，沿用各自的预热边界和完整地址范围。按同窗 baseline 配对，以总周期为主指标，同时发布 CPU/PIM 查表和翻译阻塞。仅短窗是本轮新测，整层、七单元和整模型耗时复用 Stage541 历史 case 的服务器墙钟记录。容量和地址映射冲突没有分离，硬件面积和频率没有建模。源码使用 [独立入口与审计](../../experiments/qwen-layer5-tlb-capacity/)，公共运行函数只新增显式可选的两级 TLB 项数，传输沿用原有 SSH/tmpfs 安全边界。

28 项新输出均通过本地原始 SHA/远端清单、输入布局、配置差分、计数守恒和资源校验，4 个 baseline 重现完整测量 SHA。二进制 SHA256 为 `81c60cc92dbb226b4ffe709aa3872ab5fc1d598bd658f27442872603e0e70203`，原 MMU 配置为 `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`。服务器 MemAvailable 最低 52.45 GiB，单 case 服务与 RAM 峰值相加最高 3.30 GiB 以下，运行时 swap 为 0。服务已 not-found/inactive/MainPID=0，任务 RAM 目录已释放。无仿真失败或重跑。

28 项净运行合计 5 分 11 秒。7B 的两个短窗，L1 翻倍分别省 0.342% / 0.772% 周期，单独扩大 STLB 到 4 倍均为零；1.7B 前段双扩省 1.037%。保留 7B 前段 L1 从 128 增至 256 项多 1 周期，以及共享 TLB 对 CPU 的影响。原整模型 baseline 实耗为 1.7B 53 分 49 秒、7B 2 小时 43 分 53 秒，六个新配置的预计预算不等于本轮实测整模型结果。旧发布的采样误差结论不自动适用于新容量。[逐项计数](../../reports/qwen-layer5-tlb-capacity/TABLES.md) · [SHA 与实际秒数](../../reports/qwen-layer5-tlb-capacity/results.json)

首次发布记录：内容已本地提交 `a5d7d665fde207320d2889fc6f55b7d948784f40`。普通 HTTP/1.1 push 因连接被重置而退出，随后的独立 ls-remote 连接 GitHub:443 超时。该次尝试状态为本地已保存、GitHub 未同步确认；以之后对精确提交的远端核对为准。
