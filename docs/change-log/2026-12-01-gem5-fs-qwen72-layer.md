# Qwen2.5-72B-Instruct 原生 gem5 FS 首层测量

## 输入和测量边界

本批把已有的 Qwen2.5-32B-Instruct 原生 x86 Linux 首层扩大到同系列 72B 的第 0 层。模型固定在 `495f39366efef23836d0cfae4fbe635880d2be31`，使用官方 BF16 权重和 FP32 参考计算。在正式测量前对含全部首层权重的头两个分片核对官方 SHA256。模型有 80 层，测量范围是一个完整 decoder 层。CPU 执行归一化、RoPE、注意力、残差和 SwiGLU，PIM 执行 Q/K/V/O、gate/up/down 共七项投影。

72B 使用 hidden 8192、FFN 29568、64 个查询头、8 个 KV 头、头宽 128。七块矩阵共 1,755,316,224 字节。输入复用 32B 的 55 个 prompt token 和两个固定后续 token，使用 72B 权重重建前缀首层 KV。第一个 decode token 的首层预热，第二个首层计时。七块矩阵的页内起点统一取 1984 字节，与 32B FS 的布局一致。72B 的 Linux 物理页由本批 guest 分配。

## 微架构和验收

沿用 32B 正式 gem5 二进制 `9860edba2e641b8b4230e6d7b424ad740766e5692b8f8cdc0e75f6b37e70a0a5` 和 Linux 内核 `da3d5e7dbf696b977f635d1123e06b324af873183d90111101ced005dc64e174`。单核 2 GHz x86 O3、四级 4 KiB 页，ITLB/DTLB/STLB MSHR 8/8/16，PWQ 4 槽，PTE 发起和解码各一项/周期，响应 FIFO 2 项。PIM 四个计算引擎，矩阵和向量在 PIM 本地读取，页表访问走共享计时缓存和单通道 DDR4-2400。为容纳更大的工作集，guest 内存从 1280 调至 2048 MiB。

四组为 B0 基线、C0 仅 L1 DTLB MSHR 压缩、P0 仅末级释放、X0 两者组合。每组预期每个 ROI 退休 857,088 条 PIM 指令、发出 28,283,904 次 PIM 翻译，预热和测量两个 token 的 16,384 个输出须通过原数值容限。配对使用本批相同二进制、输入和 guest 装载结束 tick，并核对机制计数、翻译故障、操作数计时读和 drain。32B 只作为相同首层协议的历史参照，各模型的降幅用各自基线计算。

服务器使用单核独立通道，主机可用内存预留 16 GiB，磁盘保留 32 GiB，各通道禁止 swap。每路先用 2 GiB，实测 OOM 后才按用户授权提高到 3 GiB；失败尝试单列。

## 来源

[固定版本官方模型](https://huggingface.co/Qwen/Qwen2.5-72B-Instruct/tree/495f39366efef23836d0cfae4fbe635880d2be31) · [同协议 32B 结果](2026-11-27-gem5-native-fs-qwen32-layer.md) · [取数与运行程序](../../experiments/gem5-fs-qwen72-layer-20261201)

## 当前验收

已完成服务器环境核对、客体维度与分片来源核查。新验收器对历史 32B 基线复核得到原值 21,390,402 周期。72B 性能等待本批原生 FS 运行验收。
