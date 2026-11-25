# 用原地操作数重测 gem5 FS PIM GEMV

用户指出 PIM GEMV 在数据侧计算。将旧配对中经系统互连的操作数计时读及 4 项在途限制移除，模拟器内部继续使用本地数值数据做精确检查。沿用同一条 Qwen2.5-32B 首层 Q 投影 GEMV、四级 4 KiB 页表、DTLB/STLB MSHR 8/16 和 PWQ 4 槽。PTE 与 CPU 继续经计时缓存和 DDR4，有限 PIM 计算延迟沿用原配置。两路共用同镜像、输入、预热与二进制，唯一开关是末级交接。[原地计算口径、源码及配置](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/140840d9220ca9e5d3750180223dbc41dc2c213e/docs/change-log/2026-11-25-fs-pim-local-operands.md)

| 测量指标 | 基线 | 末级交接 |
| --- | ---: | ---: |
| GEMV 总周期 | 975,764 | 971,957 |
| walk 等 PWQ 空位的周期 | 12,597 | 202 |
| PIM 操作数计时读 | 0 | 0 |
| PTE 计时读 | 12,892 | 12,914 |

总周期减少 3,807，缩短 0.3902%。两路均退休 25,600 条 PIM 指令，5,120 个 FP32 输出全部精确匹配。首次验收误把计时后的一次未执行推测预留取消计入 ROI 一致性检查。保留首次回执，修正验收并用原数据通过复核，限额服务均已退出。旧带计时操作数读的配对保留原结果，原地计算使用这次的独立分母。此批范围为单条 32B GEMV 和本地数据供给抽象。[验收回执与哈希](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/140840d9220ca9e5d3750180223dbc41dc2c213e/evidence/20261125/fs-pim-local-operands.json)
