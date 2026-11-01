# 2026-11-01 12:45轮次：Stage541首层四配置完成

用户目标仍是用已有1.7B/7B完整参考校准统一整层采样，夜间自动接续。本轮只观察和独立验收原队列，未启动第二控制器、重跑case、改硬件、改预热或扩大模型。科学Stage542的176项保持已完成，不启动。

## 进展、结果与边界

12:26:51完成qwen7b-layer-001-w1-pc_role_stride；12:47:31完成qwen7b-layer-001-w4-baseline并自动接续w4-pim_l1。12:49验收77/120正式＋2gate，其中1.7B60项、7B17项，余43项。首层前1层预热四配置的测量退休4,307,759、PIM227,584、PIM翻译7,510,272、CPU翻译705,767均相同；使用本单元同预热baseline：

| 配置 | 周期 | 周期减少 | speedup／IPC比 |
|---|---:|---:|---:|
| baseline | 14,704,022 | 0 | 1 |
| PIM L1 | 13,450,951 | 8.521960862% | 1.093158543 |
| PIM STLB | 13,476,919 | 8.345356121% | 1.091052191 |
| pc_role_stride | 14,711,598 | −0.051523318% | 0.999485032 |

公式为1−case_cycles/baseline_cycles、baseline_cycles/case_cycles、retired/cycles。步长预取器没有明确提速，变动低于冻结POLICY的0.1个百分点分辨线，保留负值。需求独立walk113,904→79,835，预取walk另有34,083；需求walk均值56.772782→76.141254周期，反映剩余需求walk的统计，不能直接当关键路径损失。有效L1/STLB MPKI1046.256534/26.441591→1050.124670/26.435091，分母为全部退休指令；完整自然tag/effective计数、合并等待、PTE references/transactions与预取outcomes保存在审计rows。

w4 baseline为14,613,480周期、IPC0.294779820、独立walk113,902、均值56.291084；只作为w4后续配对的基线，不用w1代算。所有数据仍来自同一1+1捕获的层间连续片段，七单元未齐，不发布7B整体误差、不代表32B/72B/405B或稳态。前1/4层预热不是新生成token数。

## 来源、验收与资源

沿用冻结binary a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe、stream_native.py SHA963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493，full_pages、2组、96周期、128B；CPU/PTE共享层级及PIM取数/返回抽象均保持，未新增PIM数据流量与PTE争用模型。五项layout SHA均4df1f08b66c4b5c647f7e5401175e558d9ec47a73d02b420df575274c407133f。前1层四项语义指纹0ddeb87945600060b0448f6ec598be9c4e44ffd1e407f4c2064e22682d86664f；w4有自己的预热输入身份。语义身份不是独立指令体hash；源大trace/GGUF没有重扫或hash。

新增可复用只读audit_resumed_cases.py：命名完成case、读取小文件SHA和实际/proc身份，从原始输出重新验收ROI、翻译/data/后端守恒、compute/128B返回；按各自unit/warmup找baseline，不调用常驻collect_once或会写validation的summarize入口。已完成五项的50个文件逐字节匹配服务器，result匹配state.completed，output/producer/config分别匹配result；settings及冻结转换器也对服务器SHA。779份资源记录满足8GiB总预算、32GiB系统余量、12GiB AS、512MiB RAM与零swap。最低MemAvailable43.150245667GiB，最高RSS＋RAM2.949838545GiB、RAM388.076847MiB。十个旧子进程现场均无相同身份。

12:48现场新controller PID2799048、start_ticks171520779、完整命令及PGID/SID匹配，w4 L1生产者/模拟器CPU2/6绑定，日志扫描序号前进；服务swap.max/current为0、OOM0。Windows收集助手PID13376、命令和StartTime03:41:00.9984433Z匹配，未并发收集。现场与审计分别见milestones/resume-live-20261101T044800Z.json、qwen7b-layer001-w1-complete-20261101-1245.json。

## 发布与待办

只提交本任务新代码、记录、冻结检查点和新增两个已完成case的小文件，不包含大trace、忽略的资源历史、运行中的case或其他工作区修改。普通GitHub查询再次出现10秒低速超时，未使用force或改远端配置；本地保存并进行普通push，最终状态另行补记。保持stage541-7b自动监测，继续原43项，不需要用户操作。

发布收尾：分支codex/pim-vecmat-20261028的结果提交e2b8d2653cfbb7a51f121ccc5a2adff4e8aede25已本地完成。25个明确任务路径，18个新原始Git blob均与来源SHA匹配；CHANGELOG中8行其他任务改动仍未暂存。普通push约21.235秒后连接github.com:443失败，本地已保存、GitHub未同步。本轮回执milestones/publication-layer001-w1-complete-20261101.json保留，后续正常重试；未更改实验进程或系统设置。
