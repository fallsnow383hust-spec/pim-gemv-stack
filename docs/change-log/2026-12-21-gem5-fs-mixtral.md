# Mixtral-8x7B-v0.1 第 0 层独立验证

## 2026-12-21 输入、宿主和存档准备

目标是把已有 Qwen 与合成稀疏实验延伸到训练过的独立 MoE。沿用 3.5 GHz（286 ps）、单核 O3、提前翻译、原生 32×32 PIM、4 对累加器、local 操作数、D=0 已访问只读页修复、THP always、8/16/4、ITLB MSHR 8、8 GiB Guest 和 16 GiB ext2。关闭 PLT、SBFP、L1 压缩。新输入只在同一 INPUT_READY 内比较。旧任务的周期不作分母。

- 服务器未发现可用缓存。HF 直连超时、镜像受限后使用 [ModelScope 官方仓库](https://modelscope.cn/models/mistralai/Mixtral-8x7B-v0.1)，revision `684831df4f7004032761bc3e0e8177c6a240af9b`。[模型卡](https://huggingface.co/mistralai/Mixtral-8x7B-v0.1) 标注 Apache-2.0。读取 config、分片索引和 tokenizer，再按范围读分片 1 的头、174 段 Layer 0 BF16 数据与 2 行词嵌入。有效请求载荷 2,904,451,865 B，不含探测、重试和传输开销。未下载完整分片或其他层。
- 31 个张量，两个 RMSNorm、8×4096 Router、Q/O 4096×4096、K/V 1024×4096、8 个专家各含两组 14336×4096 和一组 4096×14336。所有 PIM 投影零补齐量为 0，Router 留在 CPU。权重文件 2,902,540,288 B，SHA256 `c9f4656e20a28c91dcd45ca720f04130f939e18378fe7093d279f2266abce9ca`。单次活跃 788,611,072 B（27.17%，含 Router 和归一化）。
- 全文件每 4 KiB 触碰一次再存档。恢复后先完成 BOS 1 的 Layer 0，保留 KV，再计时 token 22557 的 Layer 0，最后验证两次完整输出。没有先行重复预热被测专家。未打包 NumPy BF16 输入/FP32 参考与分块 C 计算在宿主上通过，最大绝对误差 0 和 2.98e-8。预热与测量分别选中 1、5 和 2、3。后者相邻，不能证明任意专家间长跳转时的收益。Guest 要求两次路由顺序完全一致，8 个打分绝对误差均小于 0.02，4096 个输出最大绝对误差小于 0.03 且相对 L2 小于 1%。
- Xeon 宿主 Linux 7.0.0-48-generic，ext4 rw,relatime，THP madvise。普通 MAP_PRIVATE 只读，未调用 madvise。对刚写入并缓存的同一文件，顺序、再以 128 页为块跳读，均见 FilePmdMapped 2,834,432 KiB，即 1,384 个 2 MiB 映射，余下 80 KiB 等效 20 个 4 KiB 页。不能根据 KernelPageSize 4 kB 认定都是小页。此项限定在热页缓存和该内核，不能外推文件映射总是小页。ext4 临时副本只有一份，分配后余 30.92 GiB，清理后恢复 36,106,379,264 B（df -h 为 34G）。未清理历史实验。
- 旧动态稀疏日志复查，DP 未用即替换 16,315/38,123 个填入（42.80%），SPP 为 5,534/25,809（21.44%）。m=0 及时命中 45 与 34，迟到 15,301 与 15,309。SPP 周期少 14,550（0.435%），与更少浪费相符。旧日志缺少来源与目标配对，不能归因为跨块。没有重跑。
- 首次启动缺失 fs_leaf_handoff_probe.py，gem5 在导入阶段退出，未进入 Guest。保留失败回执后复制并验证同版依赖，重新启动本次唯一 9,000 秒时限的存档。18:16 现场确认该进程运行 46 分钟。此处尚未完成存档或正式测量。沿用父版 ELF `077b498bc2166e932c9267baf1d82273f458cd4c98f1c777b0e85dfd14811b18` 做存档及 B8/O8。后续仅加被动事件日志，不改预测器、时序或 ISA。权限 2,048 种组合、预测器 13 项测试通过。
- 预先定义门槛为 O8 吞吐提升 B8/O8−1 ≥15% 或 B8 PWQ 分配阻塞占 ROI ≥1%，另列周期降幅 1−O8/B8。H8+DP 的 STLB MSHR 满周期占 ROI ≥1% 触发 48 项共享容量和预取配额对照。两处 1% 是本批对“明显”的操作性定义。需额外通过 Guest 数值、32×32 退休计数、实际页幅和磁盘 DMA 核验。

[输入、宿主、历史对照与统计回执](../../evidence/20261221/fs-mixtral/)

[原生代码与日志](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/705d3eaba929ad167561561c9a85ecee05a1caa6/docs/change-log/2026-12-21-fs-mixtral.md)
