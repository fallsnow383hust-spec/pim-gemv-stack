# 第二阶段验收结论

本阶段已在 Intel Xeon 6 服务器完成并通过验收。它把原先“JSON里写着MMU参数”推进到
“有可执行、有限资源、能逐周期验证的C++翻译模块”，但还不是完整的OoO PIM模拟器。

## 1. 这次真正完成了什么

实现了数据侧 DTLB → Prefetch Buffer → STLB → PSC → radix page walk。
不是遇到miss就直接加一个常数：walk必须逐级读页表；PSC可以跳过已缓存的非叶级；
4KB、2MB、1GB页在不同级终止。MSHR、walker、页表读并发和端口均有限，满了需要等。

请求按ASID隔离；同4KB范围可合并；读写权限分别检查；错误映射返回fault。
预取请求已有合法的入口、有限缓冲区和仲裁语义，但没有引入任何预取算法。

模块已经由现有 ChampSim 的 `operable/clock` 实际驱动运行，并验证与独立运行的结果和时刻一致。
**尚未挂接 O3_CPU/ROB/LSQ，也未使用 ChampSim stock cache/DRAM 处理页表读。**
不能将“时钟适配器通过”写成“完整ChampSim PIM实现完成”。

## 2. 服务器证据

| 项目 | 实际结果 |
|---|---|
| 服务器 | server-MW54-HP0-000，Intel Xeon 674X |
| 构建 | g++ 15.2.0；Release，以及 ASan+UBSan Debug |
| C++功能/时序测试 | 每种构建32项全部通过 |
| ChampSim真实时钟适配测试 | 两种构建均通过，包括一次推进多个时钟边沿 |
| Python回归测试 | 24项全部通过 |
| trace组合 | 3种shape × 4种页策略 × 2种寄存器blocking = 24组 |
| 逐笔翻译核对 | 344,400次，PA/页大小/响应数全部匹配 |
| 混合页 | M=8193、K=129实际访问4KB与2MB叶子，不只是配置写mixed |
| 稳定性 | 重放结果包含完成顺序和周期，重复运行一致；选定重放在sanitizer与Release下一致 |

shape为 `(37,65)`、`(4096,64)`、`(8193,129)`；页策略为4KB、2MB、1GB、mixed；
accumulator pairs为1和4。矩阵仍是column-major；没有重新引入packing。

测试包括冷walk层数/时延、热TLB/PB/PSC、相联LRU、混合页共享容量、同页合并、
迟到预取被demand接管、未知大页不提前合并、权限/缺页、并发PTE cache line合并、
邻接PTE不自动预取、各资源饱和、带配额的仲裁，以及3,000请求压力测试后的资源归还。

完整原始证据：[服务器报告](stage2-server/REPORT.md)、[机器可读结果](stage2-server/results.json)、
[普通构建测试日志](stage2-server/native_tests_release.log)、
[ASan/UBSan测试日志](stage2-server/native_tests_sanitizers.log)、
[Python回归日志](stage2-server/python_regression.log)。

## 3. 模型假设必须在论文里公开

原参数表没有定义端口、探测顺序和PTE内存路径，本阶段明确补足：

- DTLB/PB/STLB顺序探测，各1 lookup/cycle；L1和STLB分别最多4个MSHR。
- 最多4个walker、每周期启动1个；PSC并行查询3种前缀、总查询2周期。
- PTE内存每次50周期，最多4个在途64B读，每周期受理1个逻辑PTE请求。
- 同一在途64B行可以合并；返回后不保留PTE行缓存，也不自动生成邻接翻译。
- 输入最多32个未完成请求；每个MSHR最多32个等待者；仅按ASID+4KB VPN提前合并。
- 混合页共用TLB总容量，并行探测各page-size的候选set；替换使用LRU。
- 映射静态；叶子read/write权限简化；未模拟完整x86权限、shootdown、ITLB负载。

50周期是可配置的隔离模型假设，**不是实测Xeon页表访问时延**。因此冷4KB的213周期、
冷2MB的163周期、冷1GB的113周期，仅是在这组假设下可手算并经测试确认的值。
完整契约见 [MMU说明](../native/mmu/README.md) 和 [v2配置](../configs/xeon6_mmu_baseline.json)。

报告中的feeder每周期尝试发送一个地址，不考虑PIM边界和寄存器依赖。
其cycles只用于检查模块排空/确定性，不能当作GEMV execution cycles、IPC或预取加速比。

## 4. PC与地址仍然能对应起来

服务器 `artifacts/stage2-server/` 中，每组包含：

- `*.jsonl`：v8指令trace。
- `*.requests.txt`：OS映射初始化和MMU请求；请求不携带mb/kb、页大小或PA答案。
- `*.requests.explain.jsonl`：仅用于解释的 `tag → event_seq/PC → operand/mb/kb → VA`。
- `*.responses.csv`：按tag关联返回PA、页大小、提交/完成周期与路径。

例：`m8193_k129_r4_mixed`。大文件留在服务器并可重生成；Git只保存代码、配置和验收证据。

## 5. 版本与复现

软件栈受测代码：`40c43dc17d0072c137f481c3851c7a24a28108f0`。
源码内容SHA256：`82bfb2207a37cd92bb9d686d845c772bc0eebd24beddcf3a8560498968ae18cd`。

ChampSim原基线：`37b76347b30ae78d014c25e7f56d2e8077574e7e`。
隔离扩展提交：`c1295e2c`；完整hash保存在服务器results.json。
验收检查原 `inc/` 与 `src/` 相对基线无变化，并逐文件检查扩展与软件栈canonical副本相同。

服务器目录：

```text
/home/xfy/projects/pim-gemv-stack              branch codex/stage2-mmu
/home/xfy/projects/ChampSim-pim-mmu-stage2     branch codex/pim-mmu-stage2
/home/xfy/projects/ChampSim                    原master工作区，保留
```

```bash
cd /home/xfy/projects/pim-gemv-stack
source .venv/bin/activate
bash scripts/run_stage2.sh /home/xfy/projects/ChampSim-pim-mmu-stage2
```

下一阶段才处理：一条PIM指令占一个ROB项、两路ZMM目的寄存器重命名与RAW、
批量翻译完成门控、故障不执行，以及固定PIM计算L/II的接入。
第二阶段通过是这一工作的前提，不是已经获得了预取收益。
