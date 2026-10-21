# 2026-10-21 · 三个原生大模型的 Oracle 实验入口

用户明确要求同时做 Xeon 大页对照和模拟器 L1/STLB Oracle，并将后者放在已有 Virtuoso 仓库。

定位到服务器 `Virtuoso-cpu-prefetch`，基于 `694cea99c70feb2b48ebce449690ddcfe29c20bd`，原分支 `codex/cpu-prefetch-experiments`。已存在 CPU cache/TLB 预取相关未提交修改，本任务没有更改或提交它们，也没有替换 `lib/sniper`。本次只新增 `experiments/translation_oracle/` 与 `simulator/sniper/config/translation_oracle/`。

新增 baseline、L1 必中、STLB 必中配置，三者共用 4 KiB、相同 CPU/缓存/内存配置，关闭数据和 TLB 预取、perfect_prefetch。原生 Xeon 结果保留在独立 `xeon-llm-perf`。

## 验收与边界

复用已有 four-streams 合成轨迹；指定 50,000 指令终止，前端 50,004，退休 49,831；三组相同。没有 warmup，**不是任何大模型，也不是完整 8+8 token 实验**。

| 条件 | 模拟周期 | 计时页表遍历 |
|---|---:|---:|
| baseline | 319770 | 1570 |
| STLB 必中 | 310590 | 0 |
| L1 必中 | 310080 | 0 |

三组功能窗口检查通过，2 MiB promotion 均为 0。该表仅说明现有分支能执行和开关生效，未验证 VA→PA 一致性，不能成为大模型的 Oracle 收益。

模拟配置是 Meteor Lake 参考核和 DDR4-2400 四通道，不是 Xeon 674X 精确模型。现有 Oracle 作用于指令与数据；L1 路径的分类型 latency 统计字段没有更新，虽然总延迟和时钟仍计入 1 周期，不能把字段为 0 理解成零延迟。大页 PPN 偏移风险及完整轨迹验收要求见上一级 README。

## 失败记录

- 初次使用 100k 终止钩子，但测试 trace 在前端 99,996 指令处结束，验收拒绝；保留 `smoke-20261021`。之后单独定义 50k 的功能测试，未覆盖旧失败。
- 原始 SIFT 录制器构建误纳入需要 ChampSim 解压依赖的 reader。隔离构建改为 writer-only，并修正相对路径和当前源码内的 BBV 布局；不修改原回放器。
- Pin 4 官方规则使用 `TOOL_CXX` 封装选择私有运行库，而旧 recorder 规则直接使用宿主编译器。修正隔离构建后，仍因旧 SIFT 的 `getcwd/read/off64_t/lseek64` POSIX 接口与 Pin 4 运行库不兼容失败。最终失败保留在 `recorder-build5.log`；这不是服务器已经安装的回放器失效。
- 因此完整三个 LLM 的 SIFT 录制与 Oracle 正式测量**未启动**，没有使用 PIM trace 或默认 4 字节 ChampSim 访问宽度冒充 AVX-512 CPU trace。

版本、配置哈希和逐组统计见 `reports/2026-10-21/`。单进程 180 秒、单核 CPU4、回放地址空间 12 GiB、构建 8 GiB、磁盘保留 64 GiB；结束后约 72.6 GiB 空闲。没有与 Xeon 正式计时并行执行本任务的编译/模拟器，没有启动 PIM Stage533 正式实验。

## 待办与同步

1. 用兼容的 Pin/SDE 工具链，或完成 SIFT 的 Pin 4 POSIX 适配，先做短 ROI 和 AVX-512 BF16 访存宽度验收。
2. 捕获相同模型输入的完整 CPU 8 warmup + 8 measured token，明确磁盘大小/运行时预算后逐模型保存；不得擅自缩小正式窗口。
3. Oracle 的相同物理映射、4 KiB 大页关闭、ROI、命中延迟与分类型统计验收。若要仅 data Oracle，新增明确范围开关和新 baseline。
4. 再做三个模型的正式比较，报告 baseline/L1/STLB 时间和两种速度差，不从真实 perf 计数推算 Oracle 速度。

当前 origin 为 `CMU-SAFARI/Virtuoso`，未向上游推送。用户自有 Virtuoso GitHub 地址待提供；本地与服务器保存新文件，项目 PIM 日志保留交接副本。2026-10-21 本机访问 GitHub 两次失败，服务器私有仓库访问缺少现成认证；不能声称 GitHub 已同步。
