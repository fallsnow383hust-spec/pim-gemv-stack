# Stage533 小样本验收

这些脚本不会启动正式工作负载，不读取模型或大 trace。

`build_windows.py` 用本地 Zig 0.13.0 构建。输入为 Stage532 已打补丁的 ChampSim
小型源码副本、fmt/nlohmann/zlib/lzma 头文件与本机 zlib/liblzma DLL。
源码副本必须放在 `BUILD_ROOT/champsim`，依赖头文件在 `BUILD_ROOT/deps/include`。
它为每个 tag 另建副本，只修改副本的 Windows 类型适配及新版本的 CPU 完成补丁。
两线程构建；输出逐文件日志、源文件/依赖哈希和二进制哈希。
同一套 Windows 适配用于旧 Stage532 与新 Stage533 的对照：
`std::min` 的 LLP64 类型、`fsync` 到 `_commit`、测试用 `setenv/unsetenv`。
这些适配没有写回历史源码，也不是 Linux 服务模型变更。

```text
python build_windows.py --source SOURCE --build-root BUILD_ROOT --zig ZIG_EXE --dll-dir DLL_DIRECTORY --tag new --attempt r1
python build_windows.py --source SOURCE --build-root BUILD_ROOT --zig ZIG_EXE --dll-dir DLL_DIRECTORY --tag new --attempt r2-aux --aux-only
```

`--aux-only` 构建 `host_async_tests` 与 `exact_latency_tests`。
旧版对照需要对 Stage532 source 另用 `--tag old` 构建。
失败尝试使用新 attempt 名重试，保留旧日志。

先运行 `pim_ooo --self-test`、`--layout-self-test`、`--bounded-self-test` 和两个独立测试程序，
再执行以下集成验收。脚本通过创建模式写入独立目录，已有目录不会覆盖：

```text
python gate_local.py --new NEW_EXE --old OLD_EXE --source STAGE533_SOURCE --output NEW_REPORT_DIRECTORY
```

它生成 36 条 PIM 的小型合成 trace，其中 6 条预热、30 条测量，包含 CPU 依赖与 CPU 数据读取。
检查八种优化模式的统一布局、实际组路由、异组并行、同组互斥、返回带宽、时间线守恒、
测量边界及 CPU RAW 唤醒时机；另测 1/4 组、慢返回、小缓冲、正数据准备延迟和非法配置。
提供旧版可执行文件时，再检查单基址与展开模式各八组的完整 JSON 相等。
此合成输入不是 BEM/LLM 性能结果，`verification.json` 中的小样本周期不能用于论文收益结论。

Linux 后续验收必须先满足项目资源守卫，再复制旧 ChampSim、同步新 `native/mmu/` 到副本的
`pim_mmu/` 并应用 `scripts/apply_bounded_core.py`。用源目录 CMake 构建与 ctest；
还需 ASan/UBSan 验收。本次服务器可用磁盘低于 125 GiB 守卫，未在那里构建或运行。
