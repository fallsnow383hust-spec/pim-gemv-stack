# Stage534 构建与合成验收

本目录不读取模型或大型 trace，不启动正式工作负载。

- `linux_gate.py ROOT --attempt UNIQUE_NAME [--asan]`：在本任务独立目录复制 ChampSim、应用补丁，构建并运行 CTest、合成集成检查及独立 MMU 测试。Release 另构建冻结的 Stage533，检查 8 个 bounded_v1 及 16 个 legacy_fixed 场景的完整 JSON 相等。ASan 同时启用 UBSan 和泄漏检查。
- `gate_split.py`：36 条 PIM（6 条预热、30 条测量），覆盖 8 种翻译对照、1/4 组、有限流水、慢返回和正数据准备延迟，检查架构依赖、时间线守恒、布局相同、返回带宽、窗口计数与 6 类非法配置。
- `gate_local.py`：保留旧有界模型验收，新增与父版本的 bounded_v1 完整输出对照。
- `build_windows.py`：使用已有 Zig、头文件及 DLL 构建独立副本；Windows 类型适配不写回历史源码。本轮可编译，运行受本机应用控制策略阻止；Linux 结果单独记录。
- `collect_local_evidence.py`：校验冻结父版本未变，输出新源码/驱动哈希与差异；不会自行宣称测试成功。

Linux 守卫保留磁盘 ≥125 GiB、系统 MemAvailable ≥16 GiB、Stage518 起累计文件逻辑大小 <15.75 GiB、运行进程树 RSS <12 GiB、进程树 swap=0。单命令构建最多 1200 秒，验收最多 180 秒，编译并行度 2；这些是既有验收边界，不是正式实验授权。每次日志目录必须不存在，重试保留旧日志；重新同步 MMU 小源码到本任务副本。进程内存为每 0.3 秒采样，不能证明两个采样点之间的峰值。

小样本用于检查机制和守恒，不用于报告 LLM 加速比。配置生成器位于源码目录 `scripts/make_split_configs.py`，只生成同一后端参数下的匹配对照。
