# 2026-10-25 · Stage524 同页翻译合并的来源与模型边界

用户目标：判断 494360 个合并等待请求，是软件栈重复请求的错误，还是 PIM 硬件时序模型的结果。本次只读核查历史源码、配置和结果，追加解释；没有修改模拟器或配置，没有启动正式、验收或微基准实验。

## 核查结论

直接机制是 MMU 的同页请求合并：L1 miss 后，按 `(ASID, VA >> 12)` 查找已有先发事务，若等待者容量允许，则加入它的等待列表。不同字节地址只要同属一个 4 KiB 页，就可以共享地址映射；合并翻译不合并 GEMV 的算术计算。软件访存序列决定是否反复访问同页，模拟的注入、提前翻译和返回时序决定这些请求是否在同一次 walk 完成前相遇。这些计数本身不是软件栈重复生成指令的证据，也没有证明真实目标 PIM 硬件会产生完全相同的合并比例。

以下为 28 层 DeepSeek、8 warmup + 8 measured decode 的原 Stage524 基线：

| 核查量 | 数值 | 含义 |
|---|---:|---|
| PIM 指令 | 12059136 | 原窗口执行的 PIM 指令数 |
| PIM 翻译请求 | 24118272 | 恰好每条两个：矩阵基址与向量 |
| walk 路径请求 | 799712 | 包含等待者 |
| 其中矩阵基址请求 | 799680 | 来自 replay.measurement.pim_matrix_base_translation.stlb_misses |
| 其中向量请求 | 32 | 合计减去矩阵基址 |
| walk 路径合并等待者 | 494360 | 61.817254% 的该路径请求 |
| 独立 PIM walk | 305352 | 同一 walk 平均服务 2.618984 个请求 |

合并等待者尚未按矩阵/向量角色逐项保存，不能给出它们各自的精确合并数。但向量 walk 路径请求总共只有 32，因此至少 494328 个合并等待者属于矩阵基址。未重新读取大 trace，未还原每个合并请求的具体 VA 或时间戳。

## 源码定位及计数澄清

- `stage524-hierarchical-oracle-v1-source/native/champsim_stage3/pim_pipeline.cc:126`：matrix_base_vector 保留完整范围用于排序，但实际翻译地址列表清空后仅加入矩阵基址和向量。这批请求数不属于原先的逐列展开翻译。
- 同文件 `:343`：只提交地址寄存器已经就绪的请求；early_translation 允许在其它源操作数未就绪时提前翻译，多个指令的翻译可以同时在途。`:383` 成功提交后递增 next_address，`:188` 拒绝重复完成。
- `native/mmu/mmu.cc:501`：按同地址空间、同 4 KiB 页合并到已有 leader，并检查 max_waiters；不另分配该等待者的下游 MSHR/walker。`:490` 成功完成后回填 TLB。
- `native/mmu/mmu.cc:264`：每个 waiter 都沿用先发事务的 `op.path` 记录完成路径；`pim_pipeline.cc:203` 将返回路径为 walk 的请求计入 stlb_misses。因此此前的请求口径 STLB-miss MPKI 更严格应称为“walk 返回路径请求 MPKI（含合并）”，不是逐次独立 STLB tag 查询失败数。分子及既有结果不修改，不与 Xeon PMU 事件直接等同。
- `native/mmu/tests.cc:478` 已有 same_4k_merge_offsets 用例：同一页的 8 个不同偏移请求应产生 1 次 walk、7 次合并，各自返回正确物理偏移。本次只阅读其断言，没有重新执行测试。

## 实际模型参数与适用范围

启动记录 process.json 指向 stage510_decode_mmu.cfg；本地同名历史配置的 SHA256 与 campaign manifest 的 mmu_sha256 一致：`2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`。使用该实际配置而非说明性 JSON 或头文件默认值：4 个 L1 查询端口、4 个 walker、每个 MSHR 最多 32 个等待请求、每周期 1 个 walk 结果回填。等待者共享先发结果；没有校准实际芯片的等待者通知开销。

本轮 case config.json 为 early_translation=true、translation_queue=32、PIM latency=32、initiation_interval=1、inflight=64。II=1 表示模型允许资源与依赖就绪后每周期启动一个 PIM 计算，并非计算本身一个周期完成。这些是旧 Stage524 的时序假设，不能替换成后来有界 PIM 配置来解释同一批结果。

因此，本次确认的是有意实现的有限同页合并机制与其计数含义；不是将该配置认证为真实硬件，也不把“关闭合并以提高 Oracle 收益”当作修复。后续若验证模型稳健性，应固定负载与基线定义，分别核查提前翻译、队列容量、合并容量和 PIM 吞吐假设的敏感性，同时保存独立 walk、合并等待者、等待时间和总周期；本次不启动这些实验。

## 证据与验证

- 结果来自 reports/stage524-hierarchical-oracle-server/28l-w8-m8/baseline 的 results.json、replay.json、config.json，三份小文件逐一通过原 RESULT_SHA256；原哈希和复算脚本见[上一条复核](2026-10-25-stage524-translation-accounting.md)。
- 历史二进制 SHA256 仍为 `fc03f8fbbc276f6388ba5adbae959e90f1e47b2b5caa65e0fdedc79f60772e1f`。当前只做结果派生和静态解释，没有新二进制。
- 另核对 mmu.cc、mmu.h、tests.cc、pim_pipeline.cc、stage510_decode_mmu.cfg 五个小文件，原始字节 SHA256 全部与历史 SOURCE_SHA256 相符。
- 数量守恒通过：PIM 请求=2×PIM 指令；walk 路径请求=独立 walk+合并等待者；矩阵与向量请求角色之和=总请求。原证据和性能数值未覆盖。
- 本次同步采用当前 codex/larger-native-budget-20261021 分支的普通 Git commit/push，只提交本次日志和 CHANGELOG 索引。同步前 ls-remote 遇到低速超时（20 秒），未据此假定远端状态；最后一次成功核验为前一条记录提交 b33fc768c8f2d35258782baf6f569d5af9a18c6d。后续普通 push 若发现远端分叉应拒绝，不使用 force；最终提交及同步状态见会话收尾。

## 同步结果

机制解释已在本地提交 b55d0af。普通 push 连接 github.com:443 失败（约 21 秒超时），没有得到成功推送确认。本地已保存、GitHub 未同步；本条追加同步失败证据，不以此前提交的成功同步代替本次核验。
