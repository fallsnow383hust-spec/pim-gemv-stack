# 2026-10-21 · Xeon 完整 decode 大页对照与 Virtuoso Oracle 分工

用户要求对最初三个完整 decode 大模型增加 L1/STLB 理想命中 Oracle，同时做 Xeon 实际大页对照；Oracle 放进服务器已经可运行的另一份 Virtuoso 仓库。

## 已完成的 Xeon 实测

独立 `xeon-llm-perf` 新增进程内页策略分配器和配对 runner。两臂采用相同匿名权重加载、2 MiB 对齐与原有算术库，分别 NOHUGEPAGE / HUGEPAGE；大页组加载后进行一次局部 COLLAPSE，准备时间另记，不计入 decode。

三个模型仍为全层、55 prompt、8 warmup + 8 measured token、BF16 权重/FP32 KV、CPU2 单线程，非 GEMV-only。原库指令路径为 AMX prefill / AVX-512 BF16 decode，无 oneDNN。所有来源和元数据、源码/二进制/库哈希、完整输入、事件范围及原始数据已进入独立仓库。

18 次预验收、174 次正式原生短窗口完成：5 对 wall/model + 8 组 PMU × 3 对/model。144 份 perf 记录 running=100%，174 次实际页覆盖率验收通过，测量窗口无 minor/major fault。Linux 20 项单元测试全部通过。

| 模型 | 配对耗时变化（THP 相对同版 4 KiB） | 合计 STLB-miss MPKI：4 KiB → THP |
|---|---:|---:|
| SmolLM2-135M | +2.46%（变慢） | 0.069097 → 0.001238 |
| Qwen2.5-0.5B-Instruct | -3.04% | 0.047664 → 0.000453 |
| SmolLM2-1.7B-Instruct | -5.87% | 0.086308 → 0.000512 |

THP 权重覆盖率 99.75%–99.99%，4 KiB 组为 0%。初次 Qwen 仅约 90.40%，低于预先设定 95% gate，失败保留；修复后重新预验收，没有降低门槛。早期 llama API 字段构建失败同样保留。旧源码归档属于失败开发版，最终二进制 SHA256 为 `29d23015725129799e72840e7a792a247b0b358bc8403cfa4f6ad5fb2cb61b31`。

代码和完整报告：[Xeon GitHub 日志](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/page-policy-20261021/docs/change-log/2026-10-21-page-policy.md)、[原始结果报告](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/page-policy-20261021/reports/page-policy-2026-10-21/REPORT.md)。分支 `codex/page-policy-20261021`，实验提交 `8f24c3e`，收尾提交 `0c7168b547647426419a931481cd7f00cdf70d1b`。

## Virtuoso 已落地与未完成项

工作进入既有 `Virtuoso-cpu-prefetch` 仓库，服务器 `/home/xfy/projects/Virtuoso-cpu-prefetch`；本地对应 Documents/ChatGPT/specworkload 下的同名仓库。原基点 `694cea99c70feb2b48ebce449690ddcfe29c20bd`，新分支 `codex/translation-oracle-20261021`，提交 `aa0b578a6a5c7521d8211fc237b743f707ed4d5e`。未更改现有模拟器源码/二进制，未提交其他 CPU/TLB 预取实验的未提交修改。

新增 baseline/L1 必中/STLB 必中配置、受限功能 runner、独立 SIFT 录制器构建入口、验收记录。三配置统一 4 KiB 页和参考 CPU/DRAM 参数，关闭预取。50k 合成 smoke 三组退休指令均 49,831、前端均 50,004；计时 PTW 分别为 1570/0/0，说明路径生效。首轮 100k 触及短 trace EOF，验收拒绝并保留。

**三个完整 LLM 的 Oracle 正式实验未启动。**隔离 SIFT 构建已解决 reader 依赖和 Pin 4 编译器封装问题，但旧 POSIX 接口仍与 Pin 4 运行库不兼容。现有回放器可以运行，并不意味着新 CPU 轨迹录制器可用。没有用 PIM trace、4 字节默认宽度的 ChampSim trace 或合成 smoke 冒充 AVX-512 大模型结果。

源码审查另发现：现有 Oracle 覆盖指令与数据，不能称为仅 DTLB；默认模拟核是 Meteor Lake 参考配置，不是 Xeon 精确模型；理想 STLB 的 2 MiB PPN 偏移处理存在风险，因此新功能测试锁定 4 KiB。完整 VA→PA 一致性、ROI/预热与 AVX-512 宽度/时延模型仍待验收。详细入口和证据副本见 [Oracle README](../../reports/virt-translation-oracle-20261021/package/experiments/translation_oracle/README.md) 与 [Oracle 日志](../../reports/virt-translation-oracle-20261021/package/experiments/translation_oracle/docs/change-log/2026-10-21-bootstrap.md)。

## 比较和资源边界

旧完整 decode 使用 mmap，新两臂均为匿名加载；只能以本次同版 4 KiB 臂计算 THP 加速比。旧 63 次 whole-decode / 96 次 GEMV-only 仍是各自条件下的记录，不能混算。实际页策略变化不是“必定 TLB hit”，也会改变物理内存与缓存行为；5 对非独占服务器短窗口不能证明纯翻译因果或统计显著性。

模型参数更大可能提高绝对翻译压力，但 MPKI 分母也变大；低 MPKI 不等于 L1→STLB 命中成本为零，walker 活跃率也不是可消除停顿比例。此次负收益未删除。保留 12 GiB/180 秒进程上限、32 GiB 可用内存/64 GiB 空闲磁盘、原生仓库 256 MiB 限制。没有并发本任务模拟器与 Xeon 正式计时，没有 sysctl/全局 THP 更改，没有降低资源门槛。Stage533 PIM 正式大规模实验依旧未启动。

## 同步记录

本机到 GitHub 初期多次连接失败，服务器私有仓库读取缺少现成认证；原生 main 推送又被自动审批拒绝（远端未核验、结果文件较多）。改用独立 codex 分支后网络恢复，普通 push 成功，未强推、未合并默认分支。

Virtuoso origin 是 CMU-SAFARI 上游；没有向其推送用户实验，已询问用户自己的 GitHub 地址。该仓库代码和提交已保存在本地及服务器，本项目保存可审查的小型交接副本；**不能把项目副本同步描述成用户 Virtuoso fork 已同步**。完整大模型 Oracle 仍需解决录制与一致性验收后才能正式执行。

**最终同步核验**：原生 `xeon-llm-perf` 的 `codex/page-policy-20261021` 已成功推送至 `0c7168b`，服务器同一提交。Virtuoso 本地/服务器均为 `aa0b578`，未推送上游。PIM 总项目独立分支 `codex/xeon-thp-oracle-20261021` 两次普通 push 均在连接 GitHub 443 时超时，因此此项目为 **本地已保存、GitHub 未同步**。这不撤销已成功推送的原生仓库结果。最终现场检查没有 page_policy/run_smoke/build_recorder 运行进程，磁盘剩余 72.63 GiB；不自动恢复或重跑正式实验。
