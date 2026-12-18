# 8 GiB Linux FS 统一 STLB Oracle 和两组 THP 对照

## 2026-12-18 实现与初验

目标是在不改 PIM 指令与预测器的前提下，测量文件映射 Qwen2.5-32B 完整首层和 32×32 BSR SpMV 的 PIM STLB 缺失代价。两种负载各自比较 B8、O8。两项都让 Linux 5.4.49 以 transparent_hugepage=always 启动。允许内核自行决定实际页幅。

- 新配置使用 8 GiB RAM 和 16 GiB 稀疏 ext2 镜像。保留单模拟核、3.5 GHz（286 ps）、四级页表、ITLB 8、DTLB 8、STLB 16 个 MSHR、4 个 PWQ、1,536 项十二路 STLB、8 拍延迟、L2 StridePrefetcher 和原 PIM 本地操作数、提前翻译、四对累加器。PIM 翻译宽度 2，最多 32 项。Handoff、压缩、SBFP、DP、SPP、PLT 和 L1 Oracle 均关闭。
- 原始 Oracle 在 PS 大页分支回退到时序 PTW。本次同一 Oracle 在各级实际叶子处构造带正确地址、页幅与权限的翻译。沿用原有 hasPim 条件，向量和矩阵均在范围内。纯 CPU 请求正常计时。理想命中仍支付 L1、排队和 STLB 查询成本。4 KiB、2 MiB 和 1 GiB 叶分别需要 4、3 和 2 次无时序功能读取。仅前两种页幅缓存到当前 STLB。不能把覆盖前记录的标签缺失当成实际执行的 walk。
- 每负载先在 Atomic 模式启动、加载、触页，停在 INPUT_READY。保存 checkpoint 后，B8、O8 从同一个负载专属存档恢复，切到 O3，预热一遍，清统计后测第二遍，最后验算。旧配置仅 1280 MiB，磁盘 32 MiB，七个权重匿名映射。旧 B8 不作新分母。
- Qwen 使用同一层输入和参考输出。七个矩阵共 975,175,680 字节，保留各自 1,984 字节偏移。将 BF16 矩阵放进客体常规文件并用只读私有 mmap 访问，辅助张量沿用原始输入尾部。逐页预读后才存档，比较预热和测量前后的主缺页数，另查测量期磁盘 DMA。
- BSR 是生成的三维七点耦合扩散算子，32³ 个节点、每节点 32 个变量。采用 223,232 个非零稠密块，436 MiB 匿名 BF16 数据，不强制大页。每条 PIM 处理一个 2 KiB 对齐块，四行交错发射。独立整数模板验证两遍各 1,048,576 个输出。它用于回答此结构本身的翻译上限，不能外推到全部稀疏矩阵，也不代表真实生产轨迹。
- 编译限两个宿主核和 8 GiB，配对任务分别绑定 16、18，每实例限一核、10 GiB 驻留上限、禁用交换、7,100 秒。保留 32 GiB 内存和磁盘余量。未修改 KVM 权限。程序运行前核对前次 campaign 完成、无在跑 gem5 和同类服务。初验通过 C++ 真实函数提取测试、BSR 宿主机参考、Qwen 镜像文件系统检查。此处尚无正式 FS 性能结论，后续另记。

### 来源与哈希

- 原生仓库父提交 a2a8e3a1d0dffe2ad0e3a85beb18d7c66de7d1d0，主项目父提交 d632db3ae84b1ec89203a289811e6ce842c7ef64。上游 gem5 固定 fed0e07e930fecf1e73dce94dd44e69a5bf70c46。
- 复用 fs-pwq-quota-thp-20261216-v1 的已验收源树及未改动对象。父 ELF 234cf82a6652022d95251ab0cc8f8cb46ab578c6a1163cc9a0e43493675dd9dd。仅重编 Walker 并重新链接，实验 ELF c0cd9c06d00c6d043ffd94d47dc8e59178c6b94f6b958c6ea9372204e37a0865。
- fs-qwen32-layer-20261127-v1 已验收输入清单中的载荷标识 151b6e4714ec5a78bf7db57058521691d0661ae9c9234ecde58428e93461fe98。沿用原清单和大小，未为记录重读 GGUF、trace 或重算载荷散列。镜像、模型、存档和原始绝对路径不上传。

[原生代码与日志](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/a7135f731d445db6b1c64342784f960b5c753d45/docs/change-log/2026-12-18-fs-thp-file-bsr.md)
