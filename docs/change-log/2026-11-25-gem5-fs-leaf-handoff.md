# gem5 原生 x86 FS Leaf-Handoff

用户授权按 Leaf-Handoff V1.0 实施并可新建仓库。选择沿用已有独立 `pim-gemv-gem5` 仓库，开 `codex/gem5-fs-leaf-handoff-20261125` 隔离分支，阶段提交 `fce99ec8fbbcfd8bd5f2fb20ced19e11281f367a` 经普通推送和远端核验。上游 gem5 固定为 `fed0e07e930fecf1e73dce94dd44e69a5bf70c46`。[gem5 实现和构建记录](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/fce99ec8fbbcfd8bd5f2fb20ced19e11281f367a/docs/change-log/2026-11-25-fs-leaf-handoff.md)

旧 Linux FS 的 ITLB/DTLB 各自进入串行 walker。新研究配置在原生计时入口接入共享 STLB、ITLB/DTLB/STLB MSHR 8/8/16、8 项 PWQ、4/8/32 的 PWC 和共用 2 项响应 FIFO。PTE 仍经 Classic L2、LLC、DRAM。开启交接后，末级请求成功交给下游才释放 PWQ，回包携带 STLB MSHR 编号和代际，复用同一解码和权限检查。关闭时 PWQ 持有至完成。

初轮定向编译发现 `CPL0FlagBit` 缺少头文件，补齐后两个 x86 对象通过。13 项旧本地检查及 Linux 功能微测镜像的宿主校验通过。B1/P1 同镜像功能对照依赖完整构建，整套资源为原 2 编译线程/8 GiB、仿真单通道/1 GiB，主机内存/磁盘各保留 32 GiB。功能结果以 Linux guest 与 O3 正常退出、配置、计时统计和 PWQ 复用日志为准。正式 32B FS 除通过功能验收外，还需独立运行合同。原 ChampSim 与 SE 分母按各自定义保留。[固定补丁和小型验收回执](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/fce99ec8fbbcfd8bd5f2fb20ced19e11281f367a/docs/change-log/2026-11-25-fs-leaf-handoff.md)

## 18:36 追加 Linux FS 功能与容量对照

完整 x86 构建成功，Linux 实际引导、切 O3、权限异常、同 VA 重映射、GEMV 和 2048 页数据校验、排空均通过。四组配对 8/8 及一个端口重试压力项通过。B0/P0、B1/P1、B2/P2、B3/P3 依次为 0.998451×、1.001498×、1.001498×、1.018603×。P1 完整 O3 日志记录 6,894 次原末级响应到达前的 PWQ 复用。压力用例记录 8,228 次末级请求拒收后重试，响应 FIFO 满载在本批未触发。

gem5 验收提交 `4df2c0d772bbd62e02799a89ba2e348d59124aa3` 经普通推送和远端核验。配对采用同一二进制和 Linux 镜像，每项测 628,942 条指令。结果适用于 Linux FS CPU 微基准，32B 正式 FS 结果为 0 项。[逐项周期、参数、失败修复与回执](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/4df2c0d772bbd62e02799a89ba2e348d59124aa3/docs/change-log/2026-11-25-fs-leaf-handoff-validation.md)
