# 2026-10-21 · 原生14B BF16实测与数据计算说明

用户要求更大模型实测并说明如何取得数据、计算结论，已明确批准本轮40GiB地址空间、28GiB磁盘保留、24GiB系统MemAvailable保留、30GiB新输入预算，仍单进程、180秒/次、进程零swap，不删除历史文件。

独立仓库 standalone/xeon-llm-perf 新增14B配置和驱动，固定社区 Mungert/Qwen2.5-14B-Instruct-GGUF 版本375a09a006f958dbe68eb2d8d9da5fd996c0d6f0，完整BF16、48层、29,547,716,352字节。来源发布方SHA256为3e6c974a5f1b721e4dcd31c8900accf08518d32c16f7e6654c0190bbcdff97e7，不对大型权重重新hash。模型缓存位于服务器仓库外；既有结果不覆盖。

保持原算术page-policy二进制29d23015725129799e72840e7a792a247b0b358bc8403cfa4f6ad5fb2cb61b31、CPU2单线程、55prompt、8预热+8decode测量、context256/F32。计划两输入12次gate+56次正式（36perf、20wall），先验证实际ISA与资源。4k和THP均匿名加载，实际覆盖、零缺页/swap、100%计数器运行要求不变。

新增独立原始CSV复算脚本，逐项输出分子分母及公式；先用已完成7B输入A的28条旧记录验证，配对耗时减少4.263487688%，不是14B新结果。Linux26项测试全部通过，Windows24通过2跳过。测量方法见独立仓库 docs/MEASUREMENT_METHOD.md。

当前下载流程已启动，正式14B结果尚未完成。跨模型不当作纯Footprint因果配对，14B大页收益只能使用本模型同输入的4k基线。此前GitHub同步超时，收尾继续普通commit/push核验；不能声称最新结果已经同步。后续完成/失败与提交信息追加于此。
