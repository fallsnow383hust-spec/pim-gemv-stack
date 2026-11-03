# 完整第 5 层和七单元的普通 TLB 扩容回放

过去的容量实验只有每模型两个短窗。用户要求实际测量两个模型的完整第 5 层和七单元加权结果。使用 Stage541 已验收的 14 份前一层预热输入，逐项比对原缓存和历史 baseline 的起止、预热、PIM 指令数、配置及全局布局。冻结原代表单元和代表指令数，各模型第 5 层重复使用同一测量。两级单独或同时增大到 2 倍、4 倍，原 4/6 路和固定命中延迟不变；预取、Oracle 均关闭。[方案](../../reports/llm-seven-tlb-capacity/PLAN.md) · [运行及独立审计源码](../../experiments/llm-seven-tlb-capacity/)

11 月 3 日 12:29（北京时间）启动。复用已有受保护的单 case 回放函数，提供逐单元传输和逐项回收，每个原始输出 SHA 和计数在本地校验。14 项 baseline 均须重现各自 Stage541 的完整 measurement SHA，之后才能计算 84 项容量变化的收益。原回放二进制 SHA256 为 `81c60cc92dbb226b4ffe709aa3872ab5fc1d598bd658f27442872603e0e70203`，MMU 模板为 `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`，同源构建已核对。新服务 `pim-llm-seven-capacity-20261103-v1.service` 的现场状态 active，CPU 集为 2、6，MemorySwapMax 为 0。首项为 1.7B 第 5 层的基线。完整模型尚无相同容量变化的直接测量。
