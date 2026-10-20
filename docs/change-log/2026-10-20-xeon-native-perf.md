# 2026-10-20 · 新建独立 Xeon 原生地址翻译测量仓库

用户要求新建 Git 仓库，在现有 Intel Xeon 上运行相同大模型负载，用 perf 分析地址翻译。
独立仓库为 [fallsnow383hust-spec/xeon-llm-perf](https://github.com/fallsnow383hust-spec/xeon-llm-perf)，
private，可在本地 `standalone/xeon-llm-perf/` 查阅。它有独立 Git 历史，未作为本仓库
子模块或源码纳入提交。本仓库只记录交接索引，没有修改 Stage533 的实现或配置。

## 来源和运行定义

复用既有 DeepSeek-R1-Distill-Qwen-1.5B BF16 GGUF、28 层、单线程、F32 KV。
固定相同 55 prompt token 与前 16 个 teacher-forcing 输入，8 预热+8 测量 token，
context 256，prefill 不计入 PMU 窗口。每例验证 1,576 次权重 GEMV 和 448 次注意力调用。
llama.cpp 基线 930e2fa5995789efbf249a8bf61325bb626e417b。
新仓库代码提交 37dfbe3，结果提交 128c056；构建、静态库和源文件哈希在新仓库保存。
仅复用模型及已有哈希，没有为记录重新读取/hash 大 trace 或 GGUF。

原生 CPU 参考内核执行计算，未运行 Pin/PIM 仿真；固定输入与模型计算图可对应，
但 CPU 指令实现、物理布局、硬件与模拟器不同，不能将两者周期直接用于计算加速比。
也不能把原生 CPU 参考路径称为 stock llama.cpp 最佳性能。

## 验收和结果

初始 perf_event_paranoid=4 导致权限拒绝。用户操作后现场复查为 2，cycles:u 可用；
代理未自行更改系统策略。Windows 纯文本计数解析测试通过，Linux 7 项测试通过。
首轮 perf 的 ACK 尾随 NUL 处理失败，已修复并保留旧构建、失败记录。

随后 7 组 PMU 事件各 3 次，共 21 次完整测量通过；所有事件 running=100%。
每 token 时间中位数 193.042375 ms，测量内 OS minor/major faults 均为 0。
需求读、写、取指 page-walker 活跃比例中位数分别约 0.08730%、0.03503%、0.00723%。
观察到的读写 page walk 全为 4 KiB 类别。
这些是活跃周期比例，不能解释为可消除的运行时间，也不能简单相加。
当前证据不支持该原生短窗口存在很大的 demand-page-walk 瓶颈，不能外推 PIM。

单核顺序运行，未独占主机、未关闭 SMT 或锁频，未开展长窗口、多线程或页策略实验。
本次独立目录约 15.13 MiB，最大 RSS 约 3.39 GiB，没有复制模型或生成 trace。
独立原生测量的保护预算没有修改原 PIM 项目历史资源守卫。

## 保存与待办

详细分析和全部聚合计数见新仓库 `reports/2026-10-20/`，原始每例日志留在其 `runs/`。
本地与服务器独立 Git 仓库已保存结果 128c056。
GitHub 新仓库初始代码 37dfbe3 已普通推送；结果提交遇 GitHub 443 连接重置/超时，
普通重试失败，因此截至此记录 **GitHub 结果同步未确认**。
原项目远端分支检查也遇连接超时；本交接日志先本地保存，未声称远端已更新。

待网络恢复后普通 push 并核验远端提交。未改写历史、未暂存旧工作区其他修改。
