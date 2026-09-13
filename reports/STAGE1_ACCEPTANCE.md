# 第1阶段验收：ZMM ISA、地址trace与服务器复现

第1阶段通过本地与服务器验收。此阶段验证软件语义、数值结果及地址足迹；尚不包含MMU时序或预取性能。

| 项目 | 本地 | 服务器 |
|---|---|---|
| 系统 | Windows 11 | Ubuntu 26.04，Linux 7.0.0-22-generic |
| Python | 3.12.14 | 3.14.4 |
| NumPy | 2.3.5 | 2.5.2 |
| 单元测试 | 20项通过 | 20项通过 |
| 数值用例 | 48项通过 | 48项通过 |
| 页面/地址用例 | 12项通过 | 12项通过 |

48个数值用例的最终输出SHA-256跨机器全部相同；全部60个用例的地址序列SHA-256也相同。
两端归一化源码指纹相同：`1111ba8437582d6b60b15dfd861eca3379f518e335c562a463ac01d41e0c34cf`。
代码提交为 `f461757eb0d279c36b2ea9d31f71719056cabb16`。本地报告生成于提交之前，因此报告中的Git HEAD较早；源码指纹用于确认真正执行的文件内容。

## 本阶段落地的语义

- 一条PIM指令读写两个现有ZMM，每个寄存器64B，合计32个FP32元素。
- 保留每个ZMM源的RAW生产者；逻辑累加块不再成为新增架构寄存器。
- 每个输出块的初始化、最终FP32→BF16转换与存储是独立指令事件。
- 固定column-major与K寄存器blocking；R=1/2/4/8不改变数值结果。
- 由base/stride/尾块配置独立派生访存段，与存储布局ground truth和页面交叉记录对照。
- `VCVTNE2PS2BF16 dst, high, low`保持输出lane顺序；FP32中间累加不会逐tile舍入成BF16。

例如M=4096、K=64时，4KB replay页面下每条PIM覆盖32个matrix页和1个vector页；2MB/1GB replay映射下覆盖2页。
这只是页面足迹，不是实际TLB miss数量，也不是预取加速结果。

## 服务器环境与后续代码位置

服务器CPU报告为Intel Xeon 674X，具备avx512f、avx512_bf16和AMX标志。Python功能模型未执行新PIM机器码。
软件仓库位于 `/home/xfy/projects/pim-gemv-stack`，第1阶段使用独立分支 `codex/stage1-zmm-traces`。
原有main分支和安装产生的未跟踪egg-info目录保留。

已发现 `/home/xfy/projects/ChampSim`，其master当前提交为 `37b76347b30ae78d014c25e7f56d2e8077574e7e`。
这是已有GEMM/STAR扩展的版本，含未跟踪results和traces目录，尚未由本次实验改动或重新验收。
其三地址PIM语义不能直接当作当前双ZMM VMM语义；第2阶段应在独立分支/工作区中核对和适配，保留原实验数据。

## 报告和复现

- [服务器阶段报告](stage1-server/REPORT.md)
- [服务器逐case结果及源码指纹](stage1-server/results.json)
- [服务器单元测试日志](stage1-server/tests.log)
- [服务器CPU/NUMA/页面环境](stage1-server/server_profile.txt)
- [本地阶段报告](stage1-local/REPORT.md)
- [后续阶段门槛](EXPERIMENT_STAGES.md)

服务器复现：

```bash
cd /home/xfy/projects/pim-gemv-stack
bash scripts/run_stage1.sh
```

本阶段的trace是算子计算片段，GPR地址生成、分支、mask/config设置仍是外部输入。
完整CPU trace、MMU并发时序、PIM执行与翻译解耦、预取器比较均属于后续阶段，不能从本报告推导IPC或LLM speedup。
