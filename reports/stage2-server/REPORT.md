# 第2阶段：有限资源 MMU 验收报告

状态：**通过**。

运行机器：`server-MW54-HP0-000`；源码指纹：`82bfb2207a37cd92bb9d686d845c772bc0eebd24beddcf3a8560498968ae18cd`。

本报告验证翻译模块，不报告 GEMV execution cycles、IPC 或预取加速比。

## 已验收的边界

四级 radix 页表；4KB/2MB/1GB 叶子及共存；DTLB/PB/STLB 顺序探测；split PSC；
有限 MSHR、PTW、页表读端口与并发；同4KB页合并；有限等待者；带配额的 demand/prefetch 仲裁；
逐请求 PA、权限/缺页响应；ChampSim 原生 operable/clock 驱动的一致性。

尚未接入 ChampSim O3_CPU/ROB/LSQ，也未经过其 stock cache/DRAM 路径。旧 GEMM/STAR 核心保持不变。

## 可手算时延（无排队、空缓存）

默认：L1 1 + PB 2 + STLB 8 + PSC 2 + 每级页表内存50周期。

| 路径 | 默认周期 | 原因 |
|---|---:|---|
| DTLB hit | 1 | 不进入下一级 |
| PB hit | 3 | 1+2，demand提升并移除PB项 |
| STLB hit | 11 | 1+2+8 |
| cold 4KB | 213 | 1+2+8+2+4×50 |
| cold 2MB | 163 | PDE作为叶子，读3级 |
| cold 1GB | 113 | PDP作为叶子，读2级 |
| 最深PSC hit、只剩叶子 | 63 | 1+2+8+2+50 |

这些是明确配置下的模型值，不是 Intel Xeon 6 实测时延。自定义配置的实际值见 native_tests 日志。

## 服务器运行结果

```json
{
  "native_tests_per_build": 32,
  "build_modes": 2,
  "champsim_adapter_ctest_per_build": 1,
  "trace_cases": 24,
  "translations_checked": 344400,
  "deterministic_replay": true
}
```

| M | K | ZMM pairs | 页策略 | 核对请求数 | 观察到的 page shift |
|---:|---:|---:|---|---:|---|
| 37 | 65 | 1 | 4k | 144 | [12] |
| 37 | 65 | 4 | 4k | 144 | [12] |
| 37 | 65 | 1 | 2m | 144 | [21] |
| 37 | 65 | 4 | 2m | 144 | [21] |
| 37 | 65 | 1 | 1g | 144 | [30] |
| 37 | 65 | 4 | 1g | 144 | [30] |
| 37 | 65 | 1 | mixed | 144 | [12] |
| 37 | 65 | 4 | mixed | 144 | [12] |
| 4096 | 64 | 1 | 4k | 8454 | [12] |
| 4096 | 64 | 4 | 4k | 8454 | [12] |
| 4096 | 64 | 1 | 2m | 8454 | [21] |
| 4096 | 64 | 4 | 2m | 8454 | [21] |
| 4096 | 64 | 1 | 1g | 8454 | [30] |
| 4096 | 64 | 4 | 1g | 8454 | [30] |
| 4096 | 64 | 1 | mixed | 8454 | [12] |
| 4096 | 64 | 4 | mixed | 8454 | [12] |
| 8193 | 129 | 1 | 4k | 34452 | [12] |
| 8193 | 129 | 4 | 4k | 34452 | [12] |
| 8193 | 129 | 1 | 2m | 34452 | [21] |
| 8193 | 129 | 4 | 2m | 34452 | [21] |
| 8193 | 129 | 1 | 1g | 34452 | [30] |
| 8193 | 129 | 4 | 1g | 34452 | [30] |
| 8193 | 129 | 1 | mixed | 34452 | [12, 21] |
| 8193 | 129 | 4 | mixed | 34452 | [12, 21] |

每条请求的来源见 artifacts 下 requests.explain.jsonl：tag → PC/event_seq → operand/mb/kb → VA。
响应文件按 tag 对照；解释字段不进入 C++ MMU。请求由当前指令地址操作数展开，不读取注释 footprint。

此 replay 每周期尝试喂入一条地址，最多32个未完成请求；忽略PIM边界/依赖，仅用于翻译功能与资源压力验收。
其中的 cycles 是 feeder/MMU排空周期，绝不是 GEMV或CPU执行周期。

## 证据与下一阶段

完整配置、测试名称、源码hash、固定ChampSim基线与逐case结果见 results.json；编译/测试证据见同目录 *.log。
下一阶段才把批量地址挂在一条PIM ROB指令下，处理ZMM RAW、全部翻译完成门控和固定PIM计算L/II。
