# CPU 翻译 Oracle：迁入已有 Virtuoso 仓库

用户目标：对 SmolLM2-135M、Qwen2.5-0.5B-Instruct、SmolLM2-1.7B-Instruct 的完整 decode 窗口，比较 baseline、L1 必中和 STLB 必中。真实 Xeon 的大页对照保留在 `xeon-llm-perf`。

本目录是独立的实验入口；现有 CPU/TLB 预取实验与工作中的未提交修改保持原样。`run_smoke.py` **仅检查三条模拟路径是否能执行，不能生成大模型性能结论**。

## 三种条件

| 条件 | 语义 |
|---|---|
| baseline | 正常 L1 TLB、STLB、页表遍历 |
| l1_hit | 沿用上游 perfect_translation；功能性求 PA，保留 1 周期 L1 延迟，不计时 PTW |
| stlb_hit | 保留正常 L1；层级完全 miss 时按 STLB 命中处理，保留 L1+STLB 延迟 |

共同参数：现有 Meteor Lake P-core 参考模型、DDR4-2400 四通道、1 核、4 KiB 页、L1 1 周期、STLB 12 周期、4 个 walker；数据预取、TLB 预取、perfect_prefetch 全关闭。**不是 Xeon 674X 的精确模型。**现有 Oracle 同时作用于指令和数据翻译，不能把结果标成“仅 DTLB Oracle”。后续若改成 data-only，要新建基线和实验版本。

## 当前必须通过的检查

1. 原生算术与 CPU 指令轨迹：55 prompt token，8 warmup + 8 measured decode token，BF16 权重、FP32 KV、同一 teacher forcing 输入；不能使用将 GEMV 改成 PIM 标记的旧 trace。
2. 轨迹包含完整 CPU 指令、依赖、访存地址和真实访问宽度。原版 ChampSim 结构缺少每次访问宽度，回放器的默认 4 字节不能代表 AVX-512。当前合成 smoke 的 4 字节假设只适用于该测试。
3. 同一 trace、相同 VA→PA/页大小、相同预热/ROI、相同 CPU/缓存/DRAM 参数。映射不同则拒绝当作纯翻译 Oracle 加速比。
4. 验证 L1 路径无计时 PTW；STLB 路径保留 L1 miss、但无计时 PTW；计数和非零命中延迟与代码一致。L1 命中应为 1 周期，STLB 路径按当前串行模型为 13 周期。
5. 全模型结论必须经过 AVX-512 BF16 解码/时延模型支持检查及完整 8+8 token 轨迹验收；100k 合成 smoke 不满足这一条件。

## 源码审查发现

基于 upstream `694cea99c70feb2b48ebce449690ddcfe29c20bd` 及当前工作区，`mmu_designs/mmu.cc` 的 perfect L2 路径使用 `physical_address >> 12` 作为 PPN。其功能翻译函数返回的是含页内偏移的完整 PA；最终返回再次加大页偏移。对 2 MiB 页，可能重复加入偏移的高位。当前新配置强制 4 KiB，**未修改上游实现，也未认可其大页 Oracle 正确性**。

例如 PA=0x801234、页内偏移=0x1234，原表达式还原得到 0x802234。修复应先去除完整页内偏移再转为 4 KiB PPN，并对普通/Oracle 路径做相同映射验收。该发现不改变已有 Xeon 实测结果。

## 有限资源的功能检查

```sh
python3 experiments/translation_oracle/run_smoke.py \
  --out experiments/translation_oracle/results/smoke-20261021
python3 experiments/translation_oracle/build_recorder.py \
  --pin /path/to/pin-kit \
  --out experiments/translation_oracle/results/recorder-build
```

每个进程限制为单核、180 秒；回放 12 GiB 地址空间，录制器构建 8 GiB；磁盘保留 64 GiB。构建使用独立输出，不覆盖 `lib/sniper`。不要自动下载大型 trace、降低资源门槛、启动没有验收的全模型回放或把 smoke 加速比写进论文。

结果和当日日志将明确记录已完成与未完成项目。仓库 origin 当前为 CMU-SAFARI 上游；不向上游推送私人实验。项目 GitHub 中的日志副本用于交接，不能声称已经推送到用户的 Virtuoso fork。
