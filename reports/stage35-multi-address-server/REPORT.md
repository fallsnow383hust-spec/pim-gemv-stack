# Stage 3.5：PTE与CPU数据共享Cache/DRAM验收

状态：**passed**；运行节点：`server-MW54-HP0-000`。

本阶段把PTW产生的64B PTE物理cache-line接入ChampSim的L1D→L2→LLC→DRAM，
CPU结果load/store从独立入口进入同一L1D，因此二者共享端口、MSHR、下游队列和DRAM资源。

## 已验证

- Release与ASan/UBSan各通过 25 项原生契约测试。
- 回放 24 条shape/page/blocking trace，独立核对 344400 次VA→PA与 224 次CPU cache-line访问。
- MMU的固定PTE延迟参数在共享层次模式下不参与时序；PTE完成时间完全来自cache/DRAM返回。
- 64B PTE行驻留cache，但不会自动生成相邻TLB翻译；清空TLB/PSC后，相邻页仍必须walk，同时可命中已有PTE行。
- PTE请求、cache入口、MMU响应逐项守恒；Release与sanitizer结果一致，重复回放bit-identical。

- 1088项MMU传输保留容量只承载PIM TQ已派生的请求；所有case均要求其阻塞周期为0，避免它取代显式DTLB/MSHR/PTW资源成为假瓶颈。

## 聚合流量（验收trace，不是最终benchmark结论）

```json
{
  "native_tests_per_build": 25,
  "build_modes": 2,
  "traces": 24,
  "deterministic_replay": true,
  "release_sanitizer_match": true,
  "instructions": 12856,
  "translations": 344400,
  "data_accesses": 224,
  "pte_lines": 1179,
  "l1d_pte_hits": 901,
  "l1d_pte_misses": 278,
  "llc_pte_misses": 278,
  "dram_reads": 358
}
```

每个case的L1D/L2/LLC translation/data hit/miss、PTE延迟、DRAM row hit/miss与拥塞计数见results.json。

## 本阶段边界

没有启用任何翻译预取器。PIM矩阵/向量的数据服务仍是固定计算黑盒，不进入CPU cache；
共享层次只回答页表访问与普通CPU数据之间的资源干扰。输入仍是GEMV compute slice，不代表完整LLM执行。

下一阶段才能在完全相同的指令、地址、cache/DRAM资源上加入demand-only、next-page、stride及adjacent-PTE翻译预取策略。

复现命令见`scripts/run_stage35.sh`；详细日志与源码指纹见同目录results.json。
