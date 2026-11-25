# gem5 FS PWQ 四槽对照首次运行完整 32B PIM GEMV

用户要求把最新 PIM GEMV 放到原生 Linux FS PWQ 四槽配置上实际运行。沿用最新 full64 捕获的 invocation 5，用捕获内核的循环和地址序列执行 Qwen2.5-32B 首层 Q 投影 5120×5120 BF16 GEMV。使用真实 BF16 权重、确定性 BF16 输入向量和 tile 值布局适配。两项各预热一次、计时一次，使用原生 Linux 四级 4 KiB 页表、单核 O3、ITLB/DTLB/STLB MSHR 8/8/16，只有 `enable_leaf_handoff` 切换。PTE 和操作数均由计时请求提供。最终每项实际退休 25,600 条 PIM 指令，5,120 个 FP32 输出逐项精确匹配。[运行配置、输入适配和完整结果](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/fcf80703cada29ac15a68edc149140b6b487a585/docs/change-log/2026-11-25-fs-pim-gemv-pwq4.md)

| 同一 GEMV 的计时区间 | B0 基线 | P0 交接 |
| --- | ---: | ---: |
| GEMV 周期 | 29,697,716 | 29,698,068 |
| 新 walk 因 PWQ 满而等待的周期 | 14,246 | 79 |
| PWQ 占用槽周期 | 180,608 | 27,516 |
| PTE 读数 | 12,878 | 12,878 |

B0 有 85.19% 的 PWQ 槽占用花在等末级响应。P0 成功交接 12,816 次，新 walk 等待下降 99.45%，GEMV 总周期基本持平，加速比 0.999988×。32 个矩阵 VPN 经 L1/共享 STLB 后，只有未命中的页需要进入 PWQ。两路各有 844,800 次 PIM 翻译请求、844,800 次 PIM 操作数计时读及同量回包。原输入激活未保存，窗口为一条独立 GEMV。原 CPU 微基准、完整 token 与 ChampSim 结果继续使用各自配置和分母。

两条限额服务已结束。首版验收器错误要求预热边界完全清空推测命令。原始回执保留。基于原结果重新验收时，预热未返回的翻译与操作数读均为零，计时终点与最终排空一致，两项通过复核。没有重新启动模拟。原生 gem5 运行二进制、guest、源汇编、权重张量和原计数文件哈希记录于独立仓库 `codex/gem5-fs-pim-pwq4-20261125`，提交 `fcf80703cada29ac15a68edc149140b6b487a585`。[原始回执与复核摘要](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/fcf80703cada29ac15a68edc149140b6b487a585/evidence/20261125/fs-pim-gemv-pwq4.json)
