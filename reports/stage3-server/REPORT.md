# 第三阶段：真实 ChampSim OoO PIM 接入验收

状态：**passed**；机器：`server-MW54-HP0-000`。

本阶段运行实际 O3_CPU::operate、RegisterAllocator、ROB执行/完成/提交路径。
指令仍来自v8 compute slice，不是完整CPU/LLM trace；数值正确性由第一阶段验证，此处验证时序和依赖。

## 验收规模

```json
{
  "native_tests_per_build": 16,
  "build_modes": 2,
  "traces": 24,
  "timed_runs": 96,
  "instructions_checked": 51424,
  "translations_checked": 1377600,
  "annotation_corruption_invariant": true
}
```

## 四种模型仅改变一个因素

baseline：有限MMU、允许地址先于ZMM数据准备；late_address：必须等全部源寄存器；
serial_engine：PIM在途容量从64改为1；ideal_translation：仅去掉翻译等待，保留地址发送带宽、队列和计算参数。
ideal_translation是明确标记的反事实oracle，不是预取器；不声称在任意配置下构成严格数学上界。

## 按shape/page/blocking的compute-slice周期

下表包含模型取指启动和最终提交；不包含被省略的GPR地址计算、循环分支、完整LLM其他kernel。
所以不能称为真实LLM端到端时延，也不是Xeon测量。

| case | baseline | late address | serial engine | ideal translation |
|---|---:|---:|---:|---:|
| m37_k65_r1_4k | 547 | 775 | 547 | 364 |
| m37_k65_r4_4k | 407 | 469 | 486 | 224 |
| m37_k65_r1_2m | 497 | 632 | 497 | 364 |
| m37_k65_r4_2m | 357 | 419 | 436 | 224 |
| m37_k65_r1_1g | 447 | 582 | 447 | 364 |
| m37_k65_r4_1g | 307 | 369 | 386 | 224 |
| m37_k65_r1_mixed | 547 | 825 | 547 | 364 |
| m37_k65_r4_mixed | 407 | 518 | 486 | 224 |
| m4096_k64_r1_4k | 10186 | 19401 | 10186 | 9493 |
| m4096_k64_r4_4k | 9478 | 27243 | 10144 | 8625 |
| m4096_k64_r1_2m | 9686 | 17503 | 9686 | 9493 |
| m4096_k64_r4_2m | 8781 | 12985 | 9426 | 8625 |
| m4096_k64_r1_1g | 9636 | 17453 | 9636 | 9493 |
| m4096_k64_r4_1g | 8731 | 12935 | 9376 | 8625 |
| m4096_k64_r1_mixed | 10186 | 20975 | 10186 | 9493 |
| m4096_k64_r4_mixed | 9519 | 28301 | 10157 | 8625 |
| m8193_k129_r1_4k | 46584 | 120037 | 46584 | 43471 |
| m8193_k129_r4_4k | 46384 | 92744 | 69846 | 42523 |
| m8193_k129_r1_2m | 43664 | 78567 | 43664 | 43471 |
| m8193_k129_r4_2m | 42681 | 51282 | 43123 | 42523 |
| m8193_k129_r1_1g | 43614 | 78456 | 43614 | 43471 |
| m8193_k129_r4_1g | 42631 | 51385 | 43046 | 42523 |
| m8193_k129_r1_mixed | 43662 | 79281 | 43662 | 43471 |
| m8193_k129_r4_mixed | 42727 | 51835 | 43164 | 42523 |

## 保留的解释链

每个audit中的id对应原event_seq+1；记录PC、物理源/目的寄存器、真实RAW producer、派生VA/PA、
address_ready/data_ready/每个翻译完成/issue/complete/retire时间。双方ZMM在一次完成动作中同时有效，并在一条指令提交时更新。

CPU周期归因每周期只进入一个bucket；每指令translation-only/RAW-only/joint等待单独列出，不把重叠等待相加当CPU停顿。

## 假设和未完成部分

PIM L=32、II=1、engine=1、在途上限64；这些是可配置黑盒，不是AiM实测。128B返回视为理想。
使用统一的有限翻译队列；CPU load/store也经过第二阶段MMU，但数据缓存/DRAM和ITLB尚不模拟。
内存排序保守；遇到精确fault停止，不提供OS异常恢复。GPR地址目前由v8记录提供，生产用完整marker trace留至后续阶段。
没有启用预取算法；下一阶段才在已验收的同一时序模型里做无预取/传统策略比较。

代码、配置、每个case及每PC贡献见results.json；大体积逐指令audit在服务器artifacts/stage3-server。
